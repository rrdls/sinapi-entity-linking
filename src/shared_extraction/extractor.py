"""Explicit, retry-free extraction client with a shared durable cost ledger."""
from __future__ import annotations

import fcntl
import json
import time
from contextlib import contextmanager
from pathlib import Path
import httpx
from .references import REFERENCE_PROMPT_VERSION,get_reference_prompt,REFERENCE_MODELS,response_model,schema_version
from .contracts import ExtractionResponse, PROMPT_VERSION, build_artifact, digest, fingerprint, write_json

MODEL_ID='openai/gpt-5.4-nano'
PROMPT_V1='''Extraia passagens de objetos efetivamente especificados em um documento de construção.
Retorne somente JSON conforme schema. Nunca normalize, parafraseie, complete ou invente descrições.
Não atribua códigos/classes SINAPI. Ignore se o objeto possui correspondência SINAPI. Não há gold.
Cada target_quotes.text deve copiar exatamente um trecho contínuo da fonte, inclusive acentos,
espaços e quebras de linha. context_quotes preserva títulos/atributos/relações necessários ao alvo.
Selecione contexto pertinente; não inclua atributos de outro objeto. Preserve todos os atributos,
dimensões, cor, espessura mínima, condicionantes e alternativas do objeto. Não escolha alternativa.
Não separar mecanicamente por e, vírgula ou ponto. Conjuntos e constituintes (lâmpadas de luminária,
ferragens de porta, areia/base de pavimento) ficam com o objeto; referências/equipamentos citados
não viram serviços. Só extraia item independente se efetivamente prescrito, com escopo demonstrável.
Se separar exigir redistribuir sujeito, atributos ou escopo, mantenha passagem conjunta como
kind=bundle,status=needs_review,review_reasons=[inseparable_scope]. Contexto incerto requer revisão.
kind=specified_item pode ser ready somente com passagens e contexto suficientes e sem ambiguidade.
Para citação repetida, forneça anchor literal envolvente ÚNICA na fonte, contendo UMA ocorrência
da citação. Âncora só localiza; contexto necessário também deve ser citado em context_quotes.
Não forneça offsets para adivinhar ocorrência. Sem âncora verificável, marque needs_review.
Nenhuma omissão silenciosa: percorra toda fonte; inclua todos os objetos especificados.
Se só houver menções ou nenhum objeto prescrito use state=no_items com reason justificado.
Para state=items, reason=null e items não vazio. Para no_items, items vazio.
'''


PROMPT_V2=PROMPT_V1+'''
REGRAS DE DECISÃO E ECONOMIA DE SAÍDA:
Uma linha nominal de quantitativo/lista de materiais É especificação de seu objeto, mesmo sem
verbo de fornecimento/instalação e mesmo se descrever acessório, peça ou componente vendido.
Não confunda esse objeto central da linha com mera menção a um constituinte dentro de outro objeto.
Preserve sua descrição nominal e seus atributos, sem depender de correspondência em catálogo.
Um conjunto funcional explicitamente descrito (porta com ferragens, luminária com lâmpadas) é
specified_item, não bundle. bundle SEMPRE tem needs_review e motivo não vazio, NUNCA ready.
Dois tipos distintos de serviço coordenados na mesma oração, com sujeito/escopo compartilhado
cuja separação exigiria interpretação, são UM bundle needs_review (não specified_item ready).
Não misture vários objetos independentes em target_quotes de um item. Se o escopo comum não
puder ser redistribuído literalmente, preserve a passagem conjunta como bundle needs_review.
Copie as quebras de linha exatamente; não una palavras nem reflow de linhas ao citar.
Use anchor=null para toda citação que ocorre uma única vez. Só use âncora se realmente repetida.
start=null e end=null sempre: o código determina offsets. Não repita o trecho alvo em contexto.
Evite repetir grandes blocos em várias citações. Prefira uma passagem contínua suficiente que
retenha atributos e condicionantes a dezenas de recortes redundantes. Contexto compartilhado
indissociável pode permanecer em bundle para revisão, sem escolher espessuras/alternativas.
'''

SYSTEM_PROMPT='''Você recebe JSON com source_type (tipo real ou null) e text (fonte literal de construção).
Identifique todos os objetos especificados no campo text inteiro. Retorne somente JSON do schema.
Uma descrição NOMINAL específica também especifica um objeto: não é necessário verbo/ordem.
source_type=spreadsheet_csv significa linha de quantitativo: o objeto central descrito nessa linha,
inclusive peça/acessório/tubo/conexão, é especificado, mesmo sem verbo de instalar ou fornecer.
Hierarquias de sistema/seção dão contexto; não são objetos extras.
Os constituintes de outro objeto (lâmpadas da luminária, ferragens da porta, materiais/equipamentos
do pavimento) ficam com seu conjunto, sem extração extra por mera menção. Não consultar SINAPI.
Um conjunto funcional com seus acessórios é kind=specified_item, não bundle.
Objetos diferentes em oração coordenada, cujo escopo/atributos não podem ser distribuídos sem
interpretação, ficam juntos kind=bundle,status=needs_review,review_reasons=[inseparable_scope].
Bundle NUNCA é ready. Contexto ou vínculo incerto requer needs_review com motivo. Não forçar ready.
Para cada objeto, target_quotes copia passagem suficiente; context_quotes copia somente contexto
pertinente: títulos, atributos, dimensões, cores, mínimos, relações, alternativas/condicionantes.
Não agregar atributos de outro objeto. Não escolher espessura definitiva entre opções condicionais.
Copie strings literalmente do text JSON decodificado: preserve cada espaço, acento, quebra e símbolo.
Não reformatar linhas. Não resumir ou escrever descrição nova. Não atribuir códigos/classes SINAPI.
Não repetir o alvo em contexto. Prefira poucos blocos contínuos completos a recortes redundantes.
anchor=null se a citação é única. Se repetida, anchor é trecho envolvente único que contém uma só
ocorrência da citação-alvo. Sem âncora única, needs_review/repeated_quote. start e end sempre null.
Percorra a fonte inteira. state=items exige items não vazio e reason=null. no_items só quando o
texto não especifica nenhum objeto; items=[] e reason=mere_mentions ou no_specified_object.
'''

def read_key(path: Path) -> str:
    path=Path(path)
    if path.stat().st_mode & 0o777 != 0o600 or not path.is_file():
        raise ValueError('key_file_requires_0600')
    key=path.read_text().strip()
    if not key: raise ValueError('explicit_credential_required')
    return key


def strict_schema() -> dict:
    schema=ExtractionResponse.model_json_schema()
    def visit(node):
        if isinstance(node,dict):
            if 'properties' in node:
                node['required']=list(node['properties'])
                node['additionalProperties']=False
            node.pop('default',None)
            for value in node.values(): visit(value)
        elif isinstance(node,list):
            for value in node: visit(value)
    visit(schema)
    return schema


def request_body(text: str, effort: str, prices: dict, max_tokens: int=4096,source_type: str | None=None) -> dict:
    if effort not in {'low','medium','high'} or not 1<=max_tokens<=4096:
        raise ValueError('invalid_extraction_configuration')
    return dict(model=MODEL_ID,messages=[dict(role='system',content=SYSTEM_PROMPT),dict(role='user',content=json.dumps({'source_type':source_type,'text':text},ensure_ascii=False))],
                reasoning={'effort':effort},max_tokens=max_tokens,stream=False,
                provider=dict(require_parameters=True,max_price={k:float(prices[k])*1e6 for k in ['prompt','completion']}),
                response_format=dict(type='json_schema',json_schema=dict(name='literal_extraction',strict=True,schema=strict_schema())))


def upper_cost(body: dict, prices: dict) -> float:
    tokens=len(json.dumps({k:body.get(k) for k in ['messages','tools','response_format']},ensure_ascii=False).encode())+8192
    return 1.1*(tokens*(float(prices['prompt'])+float(prices.get('input_cache_write',0)))+
                body['max_tokens']*max(float(prices['completion']),float(prices.get('internal_reasoning',0)))+float(prices.get('request',0)))


class BudgetStop(RuntimeError):
    pass


@contextmanager
def exclusive_lock(path: Path):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('a') as lock:
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: raise ValueError('execution_locked') from None
        try: yield
        finally: fcntl.flock(lock,fcntl.LOCK_UN)


class Ledger:
    def __init__(self,path: Path,ceiling: float):
        self.path=Path(path); self.ceiling=float(ceiling)
        if not 0<self.ceiling<=.5: raise ValueError('budget_must_be_positive_at_most_0.50')
        self.reload()
    def reload(self):
        self.data=json.loads(self.path.read_text()) if self.path.exists() else dict(ceiling_usd=self.ceiling,calls=[])
        if self.data['ceiling_usd']!=self.ceiling: raise ValueError('ledger_budget_mismatch')
    @property
    def charged(self):
        return sum(c.get('verified_cost_usd',c['reserved_upper_usd']) for c in self.data['calls'])
    def reserve(self,call_id,amount,metadata,payload_hash):
        with exclusive_lock(self.path.with_suffix('.lock')):
            self.reload()
            if any(c['call_id']==call_id for c in self.data['calls']): raise ValueError('call_already_reserved_do_not_resend')
            if amount<=0 or self.charged+amount>self.ceiling: raise BudgetStop('aggregate_budget_exceeded_before_network')
            self.data['calls'].append(dict(call_id=call_id,reserved_upper_usd=amount,state='uncertain',payload_sha256=payload_hash,metadata=metadata))
            write_json(self.path,self.data)
    def complete(self,call_id,receipt):
        with exclusive_lock(self.path.with_suffix('.lock')):
            self.reload(); c=next(c for c in self.data['calls'] if c['call_id']==call_id)
            c.update(state='response_received',receipt=receipt); write_json(self.path,self.data)
    def reconcile(self,call_id,record):
        """Only a final provider generation receipt can release a completed reserve."""
        with exclusive_lock(self.path.with_suffix('.lock')):
            self.reload(); c=next(c for c in self.data['calls'] if c['call_id']==call_id)
            if c['state']!='response_received' or record.get('id')!=c['receipt'].get('generation_id') or not record.get('is_byok') is False:
                raise ValueError('unverified_generation_receipt')
            cost=float(record['total_cost'])
            if not 0<=cost<=c['reserved_upper_usd']: raise ValueError('invalid_final_cost')
            c['verified_cost_usd']=cost; c['final_provider_receipt']=record; write_json(self.path,self.data)


class Extractor:
    schema_version='1'
    prompt_version=PROMPT_VERSION

    def build_error(self,source,*,run_id,config_fingerprint,errors):
        return build_artifact(source=source,proposals=[],state='error',reason=None,run_id=run_id,config_fingerprint=config_fingerprint,model_id=MODEL_ID,effort=self.effort,errors=errors)

    def __init__(self,*,key: str,ledger: Ledger,prices: dict,effort='low',client=None,timeout=120,max_tokens=4096):
        if not key: raise ValueError('explicit_credential_required')
        self.key=key; self.ledger=ledger; self.prices=prices; self.effort=effort; self.timeout=timeout; self.max_tokens=max_tokens
        self.client=client or httpx.Client(transport=httpx.HTTPTransport(retries=0),timeout=timeout)
    def extract(self,source: dict,*,run_id: str,config_fingerprint: str,raw_dir: Path,call_id: str) -> dict:
        body=request_body(source['text'],self.effort,self.prices,self.max_tokens,source_type=source.get('metadata',{}).get('source_type'))
        self.ledger.reserve(call_id,upper_cost(body,self.prices),dict(chunk_id=source['chunk_id'],effort=self.effort,prompt_version=PROMPT_VERSION),fingerprint(body))
        start=time.monotonic(); raw=None; error=None; usage=None; raw_ref=None; raw_hash=None; proposals=[]; state='error'; reason=None
        try:
            res=self.client.post('https://openrouter.ai/api/v1/chat/completions',json=body,headers={'Authorization':'Bearer '+self.key},timeout=self.timeout)
            # Store raw provider reply, with a defensive secret redaction, before parsing it.
            content=res.text.replace(self.key,'[REDACTED]'); raw_dir=Path(raw_dir)
            raw_path=raw_dir/(digest(call_id)+'.json'); write_json(raw_path,dict(http_status=res.status_code,body=content))
            raw_ref=str(raw_path); raw_hash=digest(raw_path.read_bytes())
            self.ledger.complete(call_id,dict(http_status=res.status_code,raw_response_ref=raw_ref,raw_response_sha256=raw_hash))
            res.raise_for_status(); raw=json.loads(content); usage=raw.get('usage')
            self.ledger.complete(call_id,dict(http_status=res.status_code,generation_id=raw.get('id'),usage=usage,raw_response_ref=raw_ref,raw_response_sha256=raw_hash))
            choice=raw['choices'][0]
            if choice.get('finish_reason')!='stop': error='truncated_response'
            else:
                parsed=ExtractionResponse.model_validate_json(choice['message']['content'])
                proposals=parsed.items; state=parsed.state; reason=parsed.reason
        except httpx.TransportError: error='transport_failure_uncertain'
        except Exception: error='invalid_response'
        kwargs=dict(source=source,proposals=proposals,state=state,reason=reason,run_id=run_id,config_fingerprint=config_fingerprint,
                    model_id=MODEL_ID,effort=self.effort,usage=usage,elapsed_seconds=time.monotonic()-start,raw_response_ref=raw_ref,raw_response_sha256=raw_hash,errors=[error] if error else [])
        try: return build_artifact(**kwargs)
        except Exception:
            kwargs.update(proposals=[],state='error',errors=['invalid_response']); return build_artifact(**kwargs)


# Explicit legacy name; Extractor remains available for earlier Python callers.
LiteralExtractor = Extractor


class ReferenceExtractor(Extractor):
    schema_version='3'
    prompt_version=REFERENCE_PROMPT_VERSION

    def __init__(self,*,prompt_version=REFERENCE_PROMPT_VERSION,model_id=MODEL_ID,**kwargs):
        get_reference_prompt(prompt_version)
        if model_id not in REFERENCE_MODELS.values():raise ValueError('unsupported_reference_model')
        self.prompt_version=prompt_version;self.schema_version=schema_version(prompt_version);self.model_id=model_id
        super().__init__(**kwargs)
        # Validate before any reservation, file write or network operation.
        self.request_configuration()

    def request_configuration(self):
        from .references import reference_request_body,reference_schema
        reference_request_body(dict(dataset_id='',chunk_id='',text=''),self.effort,self.prices,self.max_tokens,prompt_version=self.prompt_version,model_id=self.model_id)
        return dict(model_id=self.model_id,effort=self.effort,prices=self.prices,max_tokens=self.max_tokens,timeout=self.timeout,retries=0,
                    schema_fingerprint=fingerprint(reference_schema(self.prompt_version)),
                    prompt_sha256=digest(get_reference_prompt(self.prompt_version)))

    def build_error(self,source,*,run_id,config_fingerprint,errors):
        from .references import build_reference_artifact
        return build_reference_artifact(source=source,response=None,run_id=run_id,config_fingerprint=config_fingerprint,model_id=self.model_id,effort=self.effort,errors=errors,prompt_version=self.prompt_version)

    def extract(self,source,*,run_id,config_fingerprint,raw_dir,call_id):
        from .references import reference_request_body,build_reference_artifact
        body=reference_request_body(source,self.effort,self.prices,self.max_tokens,prompt_version=self.prompt_version,model_id=self.model_id)
        payload=json.dumps(body,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode('utf-8')
        raw_dir=Path(raw_dir);raw_dir.mkdir(parents=True,exist_ok=True)
        payload_path=raw_dir/(digest(call_id)+'-request.json')
        # This file has exactly the bytes sent as HTTP content, never credentials.
        from .contracts import write_bytes
        write_bytes(payload_path,payload)
        self.ledger.reserve(call_id,upper_cost(body,self.prices),dict(chunk_id=source['chunk_id'],model_id=self.model_id,effort=self.effort,prompt_version=self.prompt_version,payload_ref=str(payload_path),payload_sha256=digest(payload)),fingerprint(body))
        started=time.monotonic();raw_ref=None;raw_hash=None;usage=None;parsed=None;errors=[]
        try:
            res=self.client.post('https://openrouter.ai/api/v1/chat/completions',content=payload,headers={'Authorization':'Bearer '+self.key,'Content-Type':'application/json'},timeout=self.timeout)
            content=res.text.replace(self.key,'[REDACTED]');raw_path=raw_dir/(digest(call_id)+'.json');write_json(raw_path,dict(http_status=res.status_code,body=content))
            raw_ref=str(raw_path);raw_hash=digest(raw_path.read_bytes())
            self.ledger.complete(call_id,dict(http_status=res.status_code,raw_response_ref=raw_ref,raw_response_sha256=raw_hash))
            res.raise_for_status();raw=json.loads(content);usage=raw.get('usage')
            self.ledger.complete(call_id,dict(http_status=res.status_code,generation_id=raw.get('id'),usage=usage,raw_response_ref=raw_ref,raw_response_sha256=raw_hash))
            choice=raw['choices'][0]
            if choice.get('finish_reason')!='stop':errors=['truncated_response']
            else:parsed=response_model(self.prompt_version).model_validate_json(choice['message']['content']).model_dump()
        except httpx.TransportError:errors=['transport_failure_uncertain']
        except Exception:errors=['invalid_reference_response']
        options=dict(prompt_version=self.prompt_version,source=source,response=parsed,run_id=run_id,config_fingerprint=config_fingerprint,model_id=self.model_id,effort=self.effort,usage=usage,elapsed_seconds=time.monotonic()-started,raw_response_ref=raw_ref,raw_response_sha256=raw_hash,payload_ref=str(payload_path),payload_sha256=digest(payload),errors=errors)
        try:return build_reference_artifact(**options)
        except ValueError:
            options.update(response=None,errors=['invalid_reference_response']);return build_reference_artifact(**options)
