"""Opt-in diagnostics; native stages with gold prefixes, never used by production."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
from openai import LengthFinishReasonError
from openai.types.chat import ChatCompletion

STAGES = ('class', 'group', 'caderno', 'component', 'attributes', 'retrieval', 'final')
MODEL = 'gpt-5.4-nano-openai'
MAX_TOKENS = 4096
# Standard USD/token, verified against the official model page in campaign preflight.
INPUT_PRICE, CACHED_PRICE, OUTPUT_PRICE = .20 / 1e6, .020 / 1e6, 1.25 / 1e6
DIAGNOSTIC_MODELS = {
    MODEL: ('gpt-5.4-nano', 'gpt-5.4-nano-2026-03-17', (INPUT_PRICE, CACHED_PRICE, OUTPUT_PRICE)),
    'gpt-5.4-mini-openai': ('gpt-5.4-mini', 'gpt-5.4-mini-2026-03-17', (.75 / 1e6, .075 / 1e6, 4.50 / 1e6)),
    # Conservative bound: every uncached Luna input token may incur a 30m cache write ($0.125/M).
    'gpt-6-luna-openai': ('gpt-6-luna', 'gpt-6-luna', (.125 / 1e6, .01 / 1e6, .50 / 1e6)),
}


def save(path: Path, obj: Any):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n')
    tmp.replace(path)


def gold_prefix(stage, item):
    """Only upstream fields: final answers are reserved for offline scoring."""
    c = item['gold_classification']
    fields = {'class':0, 'group':1, 'caderno':2, 'component':3,
              'attributes':4, 'retrieval':4, 'final':4}[stage]
    prefix = {k:c[k] for k in list(('classe_sinapi', 'grupo_funcional_id', 'caderno', 'componente_normalizado'))[:fields]}
    if stage in ('retrieval', 'final'):
        prefix['gold_extraction'] = item['gold_extraction']
    return prefix


def set_metrics(expected, predicted):
    expected, predicted = set(expected), set(predicted)
    return dict(hit=bool(expected & predicted), exact=expected == predicted,
                missing=sorted(expected-predicted), extra=sorted(predicted-expected))


def attribute_metrics(expected, predicted):
    return dict(exact=expected == predicted,
        missing={k:v for k,v in expected.items() if k not in predicted},
        extra={k:v for k,v in predicted.items() if k not in expected},
        contradictory={k:dict(expected=v,predicted=predicted[k]) for k,v in expected.items()
                       if k in predicted and v != predicted[k]})


def summarize(records):
    result = dict(total=len(records), errors=sum(r['status']=='error' for r in records),
        hit=sum(bool(r['metrics'].get('hit')) for r in records),
        exact=sum(bool(r['metrics'].get('exact')) for r in records))
    result['by_origin'] = {origin:{k:v for k,v in summarize([r for r in records if r['origin']==origin]).items() if k!='by_origin'}
                           for origin in sorted({r['origin'] for r in records})} if len({r['origin'] for r in records}) > 1 else {}
    return result


def gold_groups(store, prefix):
    from chain_kg import pipeline as p
    return [p.FunctionalGroupCandidate(classe=prefix['classe_sinapi'],
        grupo_funcional_id=g['grupo_funcional_id'], grupo_funcional_label=g.get('grupo_funcional_label'),
        trecho='') for g in store.list_functional_groups(prefix['classe_sinapi'])
        if g['grupo_funcional_id']==prefix['grupo_funcional_id']]


def native_stage(stage, text, prefix, *, store, allowed_classes, trace=None, collector=None):
    """Call the real stage functions; no prefix is predicted during this call."""
    from chain_kg import pipeline as p
    product = p.TextualProduct(product_text=text, source_excerpt=text)
    common = dict(model_key=MODEL, temperature=0, reasoning_effort='medium',
                  langfuse_enabled=False, chunk_text=text, trace_recorder=trace,
                  token_usage_collector=collector)
    if stage == 'class':
        return p.classify_sinapi_classes(text, kg_store=store, allowed_sinapi_classes=allowed_classes, **common).model_dump()
    if stage == 'group':
        return p.classify_functional_groups(product, sinapi_class_codes=[prefix['classe_sinapi']], kg_store=store,
                                           functional_group_top_k=None, **common).model_dump()
    groups = gold_groups(store, prefix)
    if len(groups) != 1:
        raise ValueError('Gold functional group not uniquely available')
    if stage == 'caderno':
        entries = p._caderno_entries_for_functional_groups(store, groups)
        return p.classify_cadernos_by_functional_group(product, caderno_entries=entries, kg_store=store,
                                                      caderno_top_k=None, **common).model_dump()
    entries = [e for e in p._component_entries_for_functional_groups(store, groups)
               if e['caderno'] == prefix['caderno']]
    if stage == 'component':
        output = p.resolve_product_components_by_caderno(product, classe_codigo=prefix['classe_sinapi'],
                                                       component_entries=entries, **common).model_dump()
        output['selected'] = normalize_components(output['component_candidates'], entries)
        return output
    if stage == 'attributes':
        return {'branches':[dict(componente=component, output=p.resolve_product_attributes(
            product, prefix['caderno'], component, text, kg_store=store,
            functional_group_id=prefix['grupo_funcional_id'], **common).model_dump())
            for component in prefix['componente_normalizado']]}
    retrieval_inputs = [dict(component_item=p.ClassComponentResolutionCandidate(
        caderno=prefix['caderno'], componente=component, grupo_funcional_id=prefix['grupo_funcional_id'],
        grupo_funcional_label=groups[0].grupo_funcional_label), attributes=prefix['gold_extraction'])
        for component in prefix['componente_normalizado']]
    branches, candidates, _ = p._retrieve_class_component_branches(
        kg_store=store, retrieval_inputs=retrieval_inputs, limit_candidates=15)
    pool = dict(branches=branches, candidates=[c.model_dump() for c in candidates])
    if stage == 'retrieval':
        return pool
    if not candidates:
        return dict(**pool, decision=None, unreachable=True)
    decision = p._disambiguate_class_component_candidates(product=product, text=text,
        component_branches=branches, global_candidates=candidates, model_key=MODEL, temperature=0,
        reasoning_effort='medium', langfuse_enabled=False, disambiguation_mode='llm',
        disambiguation_top_k=1, token_usage_collector=collector, trace_recorder=trace)
    return dict(**pool, decision=decision.model_dump(), unreachable=False)


def normalize_components(candidates, entries):
    """Mirror native validation: infer a missing unique group, reject invalid triples, dedupe."""
    valid = {(e['caderno'],e['componente'],e.get('grupo_funcional_id') or '') for e in entries}
    selected, seen = [], set()
    for item in candidates:
        group = (item.get('grupo_funcional_id') or '').strip()
        possible = {g for cad,comp,g in valid if (cad,comp)==(item['caderno'],item['componente']) and g}
        if not group and len(possible)==1:
            group=next(iter(possible))
        signature=(item['caderno'],item['componente'],group)
        if signature not in valid or signature in seen:
            continue
        seen.add(signature)
        selected.append(dict(item,grupo_funcional_id=group or None))
    return selected


def score(stage, item, output):
    c = item['gold_classification']
    if stage == 'class':
        return set_metrics([c['classe_sinapi']], [x['codigo'] for x in output['classes']])
    if stage == 'group':
        return set_metrics([c['grupo_funcional_id']], [x['grupo_funcional_id'] for x in output['groups']])
    if stage == 'caderno':
        expected = [(c['caderno'],c['grupo_funcional_id'])]
        return set_metrics(expected, [(x['caderno'],x.get('grupo_funcional_id')) for x in output['items']])
    if stage == 'component':
        expected = {(c['caderno'],component,c['grupo_funcional_id']) for component in c['componente_normalizado']}
        return set_metrics(expected, {(x['caderno'],x['componente'],x.get('grupo_funcional_id')) for x in output['selected']})
    if stage == 'attributes':
        branches = [dict(componente=b['componente'], **attribute_metrics(item['gold_extraction'],
            {a['name']:a['value'] for a in b['output']['attributes'] if a['value'] not in (None,'','n/a')})) for b in output['branches']]
        return dict(exact=all(b['exact'] for b in branches), branches=branches)
    expected = {x['code'] for x in item['gold_disambiguation']}
    available = {x['codigo_sinapi'] for x in output['candidates']}
    coverage = dict(gold_available=sorted(expected & available), gold_missing=sorted(expected-available),
                    candidate_count=len(available), retrieval_hit=bool(expected & available))
    if stage == 'retrieval':
        return dict(**coverage, hit=bool(expected & available), gold_recall=len(expected & available)/len(expected))
    selected = {x['code'] for x in (output.get('decision') or {}).get('candidates',[])}
    return dict(**coverage, hit=bool(expected & selected), empty=not selected,
                incorrect=bool(selected-expected), out_of_pool=sorted(selected-available))


def reusable_case(prior, calls, expected_calls):
    if prior['status']=='success':
        if len(calls)!=expected_calls or any(c['state']!='confirmed' for c in calls):
            raise RuntimeError('Confirmed case/call mismatch')
        return True
    if calls:
        raise RuntimeError('Do not retry a case with an actual paid response')
    return False


def direct_factory(original, client, *, reasoning_effort='medium', expected_model_key=MODEL):
    def factory(model_key, **kw):
        if model_key!=expected_model_key or kw.get('reasoning_effort')!=reasoning_effort:
            raise RuntimeError('Wrong model')
        llm=original(model_key, **kw)
        llm.temperature=None
        llm.max_tokens=MAX_TOKENS
        llm.streaming=False
        llm.disable_streaming=True
        llm.service_tier='default'
        if llm.root_client.base_url.host!='api.openai.com':
            raise RuntimeError('Wrong factory endpoint')
        llm.root_client.max_retries=0
        llm.root_client._client=client
        return llm
    return factory


class OpenAIGuard(httpx.BaseTransport):
    """Single sequential direct-OpenAI campaign; uncertain reservations never retried."""
    def __init__(self, root, *, ceiling, max_calls, transport=None, approved_requests=None, reasoning_effort='medium', model_key=MODEL):
        if reasoning_effort not in ('low', 'medium', 'high'):
            raise ValueError('Unsupported diagnostic reasoning effort')
        self.reasoning_effort = reasoning_effort
        self.cost_is_upper_bound = model_key == 'gpt-6-luna-openai'
        self.model_name, self.model_snapshot, prices = DIAGNOSTIC_MODELS[model_key]
        self.input_price, self.cached_price, self.output_price = prices
        self.approved_requests = approved_requests
        self.root, self.ceiling, self.max_calls = Path(root), ceiling, max_calls
        self.transport = transport or httpx.HTTPTransport(retries=0)
        ledger = self.root/'ledger.json'
        self.calls = json.loads(ledger.read_text())['calls'] if ledger.exists() else []
        if any(c['state'] != 'confirmed' for c in self.calls):
            raise RuntimeError('Prior uncertain request; automatic resume forbidden')
        self.context = {}

    def save(self):
        save(self.root/'ledger.json', dict(calls=self.calls, ceiling_usd=self.ceiling,
             accounted_usd=sum(c.get('estimated_usd',c['reserved_usd']) for c in self.calls)))

    def handle_request(self, request):
        if any(c['state'] != 'confirmed' for c in self.calls):
            raise RuntimeError('Prior uncertain request; further POST forbidden')
        if request.url.host != 'api.openai.com' or request.url.path != '/v1/chat/completions' or request.method != 'POST':
            raise RuntimeError('Unexpected host/path/method')
        body = json.loads(request.content)
        if (body.get('model')!=self.model_name or body.get('reasoning_effort')!=self.reasoning_effort
            or body.get('max_completion_tokens')!=MAX_TOKENS or body.get('stream') is not False
            or body.get('service_tier')!='default'):
            raise RuntimeError('Unexpected configuration')
        if len(self.calls) >= self.max_calls:
            raise RuntimeError('Campaign call limit')
        # JSON bytes bound text tokens conservatively, plus serialization overhead margin.
        reservation = (len(request.content)+4096)*self.input_price + MAX_TOKENS*self.output_price
        charged = sum(c.get('estimated_usd',c['reserved_usd']) for c in self.calls)
        if charged+reservation > self.ceiling:
            raise RuntimeError('Campaign budget exceeded')
        n = len(self.calls)+1
        if self.approved_requests is not None:
            approved=self.approved_requests[n-1]
            if (approved['chunk_id']!=self.context.get('chunk_id') or approved['stage']!=self.context.get('stage')
                or body.get('messages')!=[{'content':approved['prompt'],'role':'user'}]):
                raise RuntimeError('Request differs from approved prompt/order')
        call = dict(index=n, context=self.context.copy(), reserved_usd=reservation, state='reserved_uncertain')
        if self.cost_is_upper_bound:
            call['cost_basis'] = 'upper_bound_all_uncached_input_as_30m_cache_writes'
        self.calls.append(call)
        save(self.root/f'http/{n:04d}-request.json', body)
        self.save()
        response = self.transport.handle_request(request)
        response.read()
        payload = response.json()
        save(self.root/f'http/{n:04d}-response.json', payload)
        call['http_status'] = response.status_code
        call['response_model'] = payload.get('model')
        usage = payload.get('usage') or {}
        call['usage'] = usage
        if response.status_code != 200 or payload.get('model') not in {self.model_name,self.model_snapshot} or not usage:
            self.save()
            raise RuntimeError(f'Provider failure HTTP {response.status_code}; response preserved locally')
        cached = (usage.get('prompt_tokens_details') or {}).get('cached_tokens',0)
        valid_counts = all(type(usage.get(key)) is int and usage[key] >= 0
                           for key in ('prompt_tokens', 'completion_tokens', 'total_tokens'))
        if (not valid_counts or type(cached) is not int or cached < 0
            or cached > usage['prompt_tokens']
            or usage['total_tokens'] != usage['prompt_tokens'] + usage['completion_tokens']):
            self.save()
            raise RuntimeError('Invalid provider usage; reservation remains uncertain')
        call['estimated_usd'] = ((usage['prompt_tokens']-cached)*self.input_price + cached*self.cached_price
                                 + usage['completion_tokens']*self.output_price)
        call['finish_reasons'] = [x.get('finish_reason') for x in payload.get('choices',[])]
        call['state'] = 'confirmed'
        self.save()
        if 'length' in call['finish_reasons']:
            # The SDK preserves OpenAIError subclasses raised by the transport.
            raise LengthFinishReasonError(completion=ChatCompletion.model_validate(payload))
        return response

    def close(self):
        self.transport.close()
