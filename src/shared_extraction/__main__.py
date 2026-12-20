"""Command line for shared extraction and downstream consumption."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from ..sinapi.catalog_revision import (
    DEFAULT_CATALOG_COLLECTION,
    DEFAULT_CATALOG_DENSE_MODEL,
    DEFAULT_CATALOG_DENSE_VECTOR_SIZE,
)
from .contracts import digest,fingerprint,read_artifact,write_json


def extraction_arguments(p):
    p.add_argument('--chunks',action='append',required=True,help='JSONL ou DATASET=JSONL; pode repetir para múltiplas fontes.')
    p.add_argument('--chunk-ids',nargs='+');p.add_argument('--resume',action='store_true')
    from .references import REFERENCE_MODELS,REFERENCE_PROMPTS,REFERENCE_PROMPT_VERSION
    p.add_argument('--model',choices=list(REFERENCE_MODELS),default='gpt-5.4-nano')
    p.add_argument('--prompt-version',choices=list(REFERENCE_PROMPTS),default=REFERENCE_PROMPT_VERSION)
    p.add_argument('--reasoning-effort',choices=['low','medium','high'],default='low')
    p.add_argument('--budget-usd',type=float,default=.5,help='Teto agregado SOMENTE da extração; downstream usa contrato nativo e não está coberto.')
    p.add_argument('--campaign-dir',type=Path,help='Ledger compartilhado de todos os esforços/versões; padrão: diretório da execução.')


def consumer_arguments(p, mode):
    p.add_argument('--consumer-model',default='gpt-5.4-nano')
    p.add_argument('--consumer-reasoning-effort',choices=['low','medium','high'],default='low')
    p.add_argument('--disambiguation-mode',choices=['llm','rank'],default='llm')
    p.add_argument('--disambiguation-top-k',type=int,default=3)
    if mode in {'chain-kg', 'full'}:
        from ..chain_kg.graphdb_store import DEFAULT_CHAIN_KG_QUERY_ENDPOINT
        p.add_argument('--graphdb-endpoint',default=DEFAULT_CHAIN_KG_QUERY_ENDPOINT)
    p.add_argument('--limit-candidates',type=int,default=15)
    p.add_argument('--functional-group-top-k',type=int,default=3)
    p.add_argument('--caderno-top-k',type=int,default=3)
    p.add_argument('--component-top-k',type=int,default=3)
    p.add_argument('--allowed-classes',nargs='+')
    p.add_argument('--collection-name',default=DEFAULT_CATALOG_COLLECTION)
    p.add_argument('--qdrant-url',default='http://localhost:6333')
    p.add_argument('--dense-provider',choices=['ollama','openai','openrouter'],default='ollama')
    p.add_argument('--dense-model',default=DEFAULT_CATALOG_DENSE_MODEL)
    p.add_argument('--dense-vector-size',type=int,default=DEFAULT_CATALOG_DENSE_VECTOR_SIZE)
    p.add_argument('--dense-base-url')
    p.add_argument('--embedding-key-file',type=Path)
    p.add_argument('--retrieval-mode',choices=['hybrid','dense','sparse'],default='hybrid')
    p.add_argument('--retrieval-top-k',type=int,default=15)


def parser():
    p=argparse.ArgumentParser(description='Extração literal compartilhada antes da identificação SINAPI. Consumo downstream usa contrato nativo e orçamento próprio.')
    sub=p.add_subparsers(dest='mode',required=True)
    for mode,help_text in [('extract','Extrair sem importar consumidores.'),('baseline','Consumir extração persistida pela baseline.'),('chain-kg','Consumir extração persistida pelo Chain KG.'),('full','Extrair uma vez e consumir pelos dois métodos; orçamento limita só extração.')]:
        cmd=sub.add_parser(mode,help=help_text)
        cmd.add_argument('--output-dir',type=Path,required=True)
        cmd.add_argument('--key-file',type=Path,required=True,help='Credencial explícita do provedor; nunca usa .env.')
        if mode in {'extract','full'}: extraction_arguments(cmd)
        else: cmd.add_argument('--extraction-dir',type=Path,required=True)
        if mode!='extract': consumer_arguments(cmd,mode)
    return p


def parse_inputs(values):
    rows=[]
    for value in values:
        if '=' in value: dataset,path=value.split('=',1)
        else: path=value;dataset=Path(path).parent.parent.name
        rows.append((dataset,Path(path)))
    return rows


def explicit_key(path):
    # Kept local so consumer modes never import the extractor.
    if path.stat().st_mode & 0o777 != 0o600 or not path.is_file(): raise ValueError('key_file_requires_0600')
    value=path.read_text().strip()
    if not value: raise ValueError('explicit_credential_required')
    return value


def extract_stage(args,key,output):
    from .extractor import ReferenceExtractor,Ledger
    from .references import REFERENCE_MODELS,schema_version
    from .runner import run_extract,load_sources
    model_id=REFERENCE_MODELS[args.model]
    inputs=parse_inputs(args.chunks);sources=load_sources(inputs,args.chunk_ids);manifest_path=output/'manifest.json'
    if manifest_path.exists():
        if not args.resume: raise ValueError('existing_execution_requires_resume')
        previous=json.loads(manifest_path.read_text())
        expected=[{k:v for k,v in s.items() if k not in {'text','metadata'}}|{'text_sha256':digest(s['text'])} for s in sources]
        if previous['frozen']['sources']!=expected: raise ValueError('resume_source_mismatch')
        if previous['frozen']['configuration']['effort']!=args.reasoning_effort: raise ValueError('resume_effort_mismatch')
        config=previous['frozen']['configuration'];prices=config['prices']
        if config['model_id']!=model_id or previous['frozen']['prompt_version']!=args.prompt_version or previous['frozen']['schema_version']!=schema_version(args.prompt_version):raise ValueError('resume_model_or_prompt_mismatch')
        if config['max_tokens']!=4096 or config['timeout']!=120 or config['retries']!=0:raise ValueError('resume_configuration_mismatch')
        if config['budget_usd']!=args.budget_usd or config['campaign_dir']!=str((args.campaign_dir or output).resolve()): raise ValueError('resume_configuration_mismatch')
    else:
        if args.resume: raise ValueError('resume_manifest_missing')
        if output.exists() and any(output.iterdir()): raise ValueError('output_directory_not_empty')
        import httpx
        with httpx.Client(timeout=30,transport=httpx.HTTPTransport(retries=0)) as api:
            r=api.get('https://openrouter.ai/api/v1/models');r.raise_for_status()
            model=next((m for m in r.json()['data'] if m['id']==model_id),None)
            if model is None:raise ValueError('provider_model_unavailable')
            if not {'structured_outputs','reasoning','max_tokens'}<=set(model['supported_parameters']): raise ValueError('provider_parameters_unavailable')
            r=api.get('https://openrouter.ai/api/v1/credits',headers={'Authorization':'Bearer '+key});r.raise_for_status();credit=r.json()['data']
            balance=credit['total_credits']-credit['total_usage']
            if balance-args.budget_usd<.25: raise ValueError('insufficient_balance_margin')
        prices=model['pricing'];campaign=args.campaign_dir or output
        config=dict(model_id=model_id,effort=args.reasoning_effort,prices=prices,max_tokens=4096,timeout=120,retries=0,budget_usd=args.budget_usd,campaign_dir=str(campaign.resolve()),preflight_balance=balance,supported_parameters=model['supported_parameters'])
    campaign=Path(config['campaign_dir'])
    ext=ReferenceExtractor(key=key,ledger=Ledger(campaign/'ledger.json',args.budget_usd),prices=prices,effort=args.reasoning_effort,model_id=model_id,prompt_version=args.prompt_version)
    return run_extract(inputs,output,config,ext,chunk_ids=args.chunk_ids,resume=args.resume)


def consumer_options(args,method):
    options=dict(model_key=args.consumer_model,reasoning_effort=args.consumer_reasoning_effort,disambiguation_mode=args.disambiguation_mode,disambiguation_top_k=args.disambiguation_top_k)
    if method=='chain-kg': options.update(graphdb_endpoint=args.graphdb_endpoint,limit_candidates=args.limit_candidates,functional_group_top_k=args.functional_group_top_k,caderno_top_k=args.caderno_top_k,component_top_k=args.component_top_k,allowed_sinapi_classes=args.allowed_classes)
    else: options.update(collection_name=args.collection_name,qdrant_url=args.qdrant_url,dense_provider=args.dense_provider,dense_model=args.dense_model,dense_vector_size=args.dense_vector_size,dense_base_url=args.dense_base_url,retrieval_mode=args.retrieval_mode,top_k=args.retrieval_top_k,sinapi_classes=args.allowed_classes)
    return options


def graphdb_preflight(args):
    from ..chain_kg.graphdb_store import GraphDBKGStore
    return GraphDBKGStore(args.graphdb_endpoint).snapshot_provenance(args.allowed_classes)


def consume_stage(args,method,extraction_dir,output,key,*,resume=False,kg_provenance=None):
    from .consumers import consume
    from .inspection import load_inspection,decision_for_artifact
    manifest_path=extraction_dir/'manifest.json';manifest=json.loads(manifest_path.read_text());options=consumer_options(args,method)
    artifacts=[];minimal=manifest.get('frozen',{}).get('schema_version')=='3'
    try:
        inspection=None if minimal else load_inspection(manifest_path,manifest)
        for record in manifest['results']:
            path=Path(record['path'])
            if digest(path.read_bytes())!=record['sha256']:raise ValueError('extraction_artifact_hash_mismatch')
            a=read_artifact(path)
            if a['config_fingerprint']!=manifest['config_fingerprint']:raise ValueError('extraction_fingerprint_mismatch')
            if minimal and a['schema_version']!='3':raise ValueError('extraction_schema_mismatch')
            artifacts.append((a,None if minimal else decision_for_artifact(inspection,path,a)))
    except (OSError,ValueError):
        if not output.exists():
            output.mkdir(parents=True,exist_ok=False);write_json(output/'summary.json',dict(method=method,partial=True,semantic_approval=False,error='extraction_or_inspection_integrity_error',chunks=[]))
        raise ValueError('extraction_or_inspection_integrity_error') from None
    inspection_identity=None if inspection is None else dict(inspection_id=inspection['inspection_id'],receipt_sha256=inspection['receipt_sha256'])
    recorded_options=options
    if method=='chain-kg':
        if kg_provenance is None: kg_provenance=graphdb_preflight(args)
        recorded_options=options | kg_provenance
    fp=fingerprint(dict(manifest_sha256=digest(manifest_path.read_bytes()),method=method,options=recorded_options,inspection=inspection_identity))
    if output.exists():
        summary_path=output/'summary.json'
        if not resume or not summary_path.exists():raise ValueError('consumer_output_exists')
        saved=json.loads(summary_path.read_text())
        if saved.get('fingerprint')!=fp or len(saved['chunks'])!=len(manifest['results']):raise ValueError('consumer_resume_mismatch_or_interrupted_do_not_resend')
        return saved
    output.mkdir(parents=True,exist_ok=False)
    embedding_key=explicit_key(args.embedding_key_file) if args.embedding_key_file else None
    summary=dict(fingerprint=fp,method=method,options=recorded_options,budget_scope='extraction_only_downstream_native_contract',partial=len(manifest['results'])<manifest.get('counts',{}).get('planned',len(manifest['results'])),semantic_approval=False,inspection=inspection_identity,chunks=[])
    for artifact,binding in artifacts:
        result=consume(artifact,method,options,key=key,embedding_key=embedding_key,inspection=binding)
        summary['chunks'].append(result);summary['partial']|=result['partial'];summary['semantic_approval']=bool(summary['chunks']) and all(c['semantic_approval'] for c in summary['chunks']);write_json(output/'summary.json',summary)
    if not artifacts:write_json(output/'summary.json',summary)
    return summary


def execute(args):
    key=explicit_key(args.key_file)
    if args.mode=='extract':
        m=extract_stage(args,key,args.output_dir);print(json.dumps(m['counts'],ensure_ascii=False));return 0
    if args.mode in {'baseline','chain-kg'}:
        result=consume_stage(args,args.mode,args.extraction_dir,args.output_dir,key)
        print(json.dumps({'partial':result['partial'],'chunks':len(result['chunks'])}));return 2 if result['partial'] else 0
    if args.output_dir.exists() and not args.resume: raise ValueError('existing_full_requires_resume')
    kg_provenance=graphdb_preflight(args)
    args.output_dir.mkdir(parents=True,exist_ok=True)
    extract_stage(args,key,args.output_dir/'extraction')
    results={m:consume_stage(args,m,args.output_dir/'extraction',args.output_dir/m,key,resume=args.resume,kg_provenance=kg_provenance if m=='chain-kg' else None) for m in ['baseline','chain-kg']}
    summary=dict(partial=any(r['partial'] for r in results.values()),semantic_approval=all(r['semantic_approval'] for r in results.values()),budget_scope='extraction_only_downstream_native_contract',consumers={m:dict(path=str(args.output_dir/m/'summary.json'),partial=r['partial']) for m,r in results.items()})
    write_json(args.output_dir/'summary.json',summary);print(json.dumps(summary));return 2 if summary['partial'] else 0


def main(argv=None):
    args=parser().parse_args(argv)
    try: return execute(args)
    except Exception as exc:
        print(json.dumps({'status':'error','error_type':type(exc).__name__}));return 2


if __name__=='__main__': raise SystemExit(main())
