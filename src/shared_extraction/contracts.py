"""Exact quote resolution, auditable materialization and durable artifacts."""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = '1'
PROMPT_VERSION = 'literal-3'
SUPPORTED_PROMPT_VERSIONS = {'literal-1','literal-2','literal-3'}


def digest(value: str | bytes) -> str:
    return hashlib.sha256(value.encode('utf-8') if isinstance(value, str) else value).hexdigest()


def fingerprint(value) -> str:
    return digest(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')))


class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class Quote(StrictModel):
    text: str = Field(min_length=1)
    anchor: str | None = None
    start: int | None = None
    end: int | None = None


class Proposal(StrictModel):
    kind: Literal['specified_item', 'bundle']
    status: Literal['ready', 'needs_review']
    target_quotes: list[Quote] = Field(min_length=1)
    context_quotes: list[Quote]
    review_reasons: list[Literal['inseparable_scope', 'uncertain_context', 'ambiguous_reference', 'repeated_quote']]


class ExtractionResponse(StrictModel):
    state: Literal['items', 'no_items']
    reason: Literal['mere_mentions', 'no_specified_object'] | None
    items: list[Proposal]


class LiteralError(ValueError):
    pass


class AmbiguousQuote(LiteralError):
    pass


def occurrences(text: str, quote: str) -> list[int]:
    starts=[]; pos=0
    while (pos := text.find(quote, pos)) >= 0:
        starts.append(pos); pos += 1
    return starts


def resolve_quote(text: str, quote: Quote, role: str) -> dict:
    found=occurrences(text, quote.text); anchor=None
    if not found:
        raise LiteralError('quote_not_found')
    if len(found) > 1:
        anchors=occurrences(text, quote.anchor) if quote.anchor else []
        inner=occurrences(quote.anchor, quote.text) if quote.anchor else []
        if len(anchors)!=1 or len(inner)!=1:
            raise AmbiguousQuote('repeated_quote_requires_unique_anchor')
        start=anchors[0]+inner[0]
        anchor={'start':anchors[0], 'end':anchors[0]+len(quote.anchor), 'text':quote.anchor}
    else:
        start=found[0]
    end=start+len(quote.text)
    if text[start:end]!=quote.text:
        raise LiteralError('invalid_slice')
    return dict(start=start,end=end,text=quote.text,role=role,anchor=anchor)


def materialize(text: str, spans: list[dict]) -> tuple[str,list[dict]]:
    intervals=[]
    for span in sorted(spans,key=lambda s:(s['start'],s['end'],s['role'])):
        a,b=span['start'],span['end']
        if not 0<=a<b<=len(text) or text[a:b]!=span['text']:
            raise LiteralError('invalid_span')
        if intervals and a<=intervals[-1][1]:
            intervals[-1][1]=max(b,intervals[-1][1]); intervals[-1][2].add(span['role'])
        else:
            intervals.append([a,b,{span['role']}])
    out=''; mapping=[]
    for a,b,roles in intervals:
        separator='\n' if mapping else ''
        out+=separator; start=len(out); out+=text[a:b]
        mapping.append(dict(source_start=a,source_end=b,output_start=start,output_end=len(out),separator=separator,roles=sorted(roles)))
    return out,mapping


def build_artifact(*, source: dict, proposals: list, state: str, reason: str | None,
                   run_id: str, config_fingerprint: str, model_id: str, effort: str,
                   usage=None, elapsed_seconds=None, raw_response_ref=None, raw_response_sha256=None, errors=None) -> dict:
    source=dict(source); text=source['text']; source['text_sha256']=digest(text)
    items=[]; failures=list(errors or [])
    for raw in proposals:
        p=Proposal.model_validate(raw) if not isinstance(raw,Proposal) else raw
        if p.kind=='bundle' and p.status!='needs_review':
            raise ValueError('bundle_requires_review')
        if p.status=='needs_review' and not p.review_reasons:
            raise ValueError('review_requires_reason')
        targets=[]; contexts=[]; issues=list(p.review_reasons)
        for role, quotes, destination in [('target',p.target_quotes,targets),('context',p.context_quotes,contexts)]:
            for q in quotes:
                try:
                    destination.append(resolve_quote(text,q,role))
                except AmbiguousQuote:
                    issues.append('repeated_quote')
                except LiteralError:
                    failures.append('quote_not_found')
                    issues.append('invalid_literal')
        consumer_text,mapping=materialize(text,targets+contexts)
        status='needs_review' if issues or not targets else p.status
        identity=dict(dataset=source['dataset_id'],chunk=source['chunk_id'],text=source['text_sha256'],targets=targets,contexts=contexts)
        items.append(dict(item_id=fingerprint(identity),kind=p.kind,status=status,review_reasons=sorted(set(issues)),
                          target_spans=targets,context_spans=contexts,proposed_quotes=p.model_dump(),
                          consumer_text=consumer_text,consumer_text_sha256=digest(consumer_text),materialization_map=mapping))
    items.sort(key=lambda i:(min([s['start'] for s in i['target_spans']] or [len(text)]),i['item_id']))
    if state=='no_items' and (items or not reason):
        raise ValueError('no_items_requires_reason_and_empty_list')
    if state=='items' and not items:
        raise ValueError('items_cannot_be_empty')
    final='error' if failures or state=='error' else ('needs_review' if any(i['status']!='ready' for i in items) else state)
    result=dict(schema_version=SCHEMA_VERSION,prompt_version=PROMPT_VERSION,run_id=run_id,config_fingerprint=config_fingerprint,
                source=source,extraction=dict(model_id=model_id,effort=effort,state=final,reason=reason,errors=failures,
                usage=usage,elapsed_seconds=elapsed_seconds,raw_response_ref=raw_response_ref,raw_response_sha256=raw_response_sha256),items=items)
    validate_artifact(result)
    return result


def validate_literal_artifact(a: dict) -> dict:
    if a['schema_version']!=SCHEMA_VERSION or a['prompt_version'] not in SUPPORTED_PROMPT_VERSIONS:
        raise ValueError('incompatible_version')
    source=a['source']; text=source['text']
    if digest(text)!=source['text_sha256']:
        raise ValueError('source_hash_mismatch')
    if a['extraction']['state'] not in {'items','no_items','needs_review','error'}:
        raise ValueError('invalid_state')
    if a['extraction']['state']=='no_items' and (a['items'] or not a['extraction']['reason']):
        raise ValueError('invalid_no_items')
    seen=set(); order=[]
    for i in a['items']:
        if i['item_id'] in seen: raise ValueError('duplicate_item')
        seen.add(i['item_id'])
        p=Proposal.model_validate(i['proposed_quotes'])
        issues=list(p.review_reasons)
        missing_literal=False
        for q in p.target_quotes+p.context_quotes:
            try: resolve_quote(text,q,'target')
            except AmbiguousQuote: issues.append('repeated_quote')
            except LiteralError:
                issues.append('invalid_literal'); missing_literal=True
        expected_status='needs_review' if issues or not i['target_spans'] else p.status
        if i['kind']!=p.kind or i['status']!=expected_status or i['review_reasons']!=sorted(set(issues)):
            raise ValueError('item_state_provenance_mismatch')
        if p.kind=='bundle' and p.status!='needs_review': raise ValueError('invalid_bundle')
        if missing_literal and (a['extraction']['state']!='error' or 'quote_not_found' not in a['extraction']['errors']):
            raise ValueError('hidden_literal_failure')
        if i['status']=='ready' and (i['kind']!='specified_item' or i['review_reasons'] or not i['target_spans']):
            raise ValueError('invalid_ready')
        for role,spans,quotes in [('target',i['target_spans'],p.target_quotes),('context',i['context_spans'],p.context_quotes)]:
            resolved=[]
            for q in quotes:
                try: resolved.append(resolve_quote(text,q,role))
                except LiteralError: pass
            if resolved!=spans: raise ValueError('span_provenance_mismatch')
        identity=dict(dataset=source['dataset_id'],chunk=source['chunk_id'],text=source['text_sha256'],targets=i['target_spans'],contexts=i['context_spans'])
        if fingerprint(identity)!=i['item_id']: raise ValueError('item_id_mismatch')
        out,mapping=materialize(text,i['target_spans']+i['context_spans'])
        if out!=i['consumer_text'] or digest(out)!=i['consumer_text_sha256'] or mapping!=i['materialization_map']:
            raise ValueError('materialization_mismatch')
        order.append((min([s['start'] for s in i['target_spans']] or [len(text)]),i['item_id']))
    if order!=sorted(order): raise ValueError('item_order_mismatch')
    if any(i['status']!='ready' for i in a['items']) and a['extraction']['state'] not in {'needs_review','error'}:
        raise ValueError('hidden_review')
    if a['extraction']['errors'] and a['extraction']['state']!='error': raise ValueError('hidden_error')
    return a


def validate_artifact(a: dict) -> dict:
    if a.get('schema_version') in {'2','3'}:
        from .references import validate_reference_artifact
        return validate_reference_artifact(a)
    return validate_literal_artifact(a)


def write_json(path: Path, data) -> None:
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(prefix='.'+path.name,dir=path.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:
            json.dump(data,f,ensure_ascii=False,indent=2,allow_nan=False); f.write('\n'); f.flush(); os.fsync(f.fileno())
        os.replace(name,path)
    finally:
        if os.path.exists(name): os.unlink(name)


def read_artifact(path: Path) -> dict:
    return validate_artifact(json.loads(Path(path).read_text(encoding='utf-8')))


def write_bytes(path: Path,data: bytes) -> None:
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(prefix='.'+path.name,dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(name,path)
    finally:
        if os.path.exists(name):os.unlink(name)
