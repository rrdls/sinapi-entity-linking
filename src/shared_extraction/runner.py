"""Sequential, resumable extraction without downstream imports or gold access."""
from __future__ import annotations
import json
from pathlib import Path
from src.dataset.chunk_loader import load_chunks
from .contracts import digest,fingerprint,write_json,read_artifact
from .extractor import exclusive_lock, BudgetStop


def load_sources(inputs: list[tuple[str,Path]],chunk_ids: list[str] | None=None) -> list[dict]:
    rows=[];seen=set()
    for dataset,path in inputs:
        path=Path(path); file_hash=digest(path.read_bytes())
        for row in load_chunks(path):
            cid=row['chunk_id']
            if cid in seen: raise ValueError('duplicate_chunk_id')
            seen.add(cid)
            if not isinstance(row['text'],str): raise ValueError('text_must_be_string')
            rows.append(dict(dataset_id=dataset,chunk_id=cid,input_path=str(path.resolve()),input_sha256=file_hash,text=row['text'],metadata={k:v for k,v in row.items() if k not in {'text','chunk_id'}}))
    if chunk_ids is not None:
        if len(chunk_ids)!=len(set(chunk_ids)): raise ValueError('duplicate_selection')
        by_id={s['chunk_id']:s for s in rows}
        if any(cid not in by_id for cid in chunk_ids): raise ValueError('selection_not_found')
        rows=[by_id[cid] for cid in chunk_ids]
    if not rows: raise ValueError('empty_selection')
    return rows


def artifact_path(output: Path,source: dict) -> Path:
    return output/'artifacts'/(fingerprint([source['dataset_id'],source['chunk_id']])+'.json')


def run_extract(inputs,output_dir,config,extractor,*,chunk_ids=None,resume=False,stop_after=None) -> dict:
    sources=load_sources(inputs,chunk_ids); output=Path(output_dir)
    frozen=dict(schema_version=extractor.schema_version,prompt_version=extractor.prompt_version,configuration=config,
                sources=[{k:v for k,v in s.items() if k not in {'text','metadata'}}|{'text_sha256':digest(s['text'])} for s in sources])
    if extractor.schema_version=='3':
        effective=extractor.request_configuration()
        if any(config[k]!=v for k,v in effective.items() if k in config):raise ValueError('extractor_configuration_mismatch')
        frozen['execution_configuration']=effective
    fp=fingerprint(frozen);output.mkdir(parents=True,exist_ok=True)
    with exclusive_lock(output/'.run.lock'):
        manifest_path=output/'manifest.json'
        if manifest_path.exists():
            if not resume: raise ValueError('existing_execution_requires_resume')
            manifest=json.loads(manifest_path.read_text())
            if manifest['config_fingerprint']!=fp or manifest['frozen']!=frozen: raise ValueError('resume_fingerprint_mismatch')
        else:
            if resume: raise ValueError('resume_manifest_missing')
            if any(p.name!='.run.lock' for p in output.iterdir()): raise ValueError('output_directory_not_empty')
            manifest=dict(run_id=output.name,config_fingerprint=fp,frozen=frozen,results=[],counts={})
            write_json(manifest_path,manifest)
        results=[]
        for source in sources:
            path=artifact_path(output,source);call_id=fingerprint([fp,source['dataset_id'],source['chunk_id']])
            if path.exists():
                previous=next((r for r in manifest['results'] if r['path']==str(path.resolve())),None)
                if previous and digest(path.read_bytes())!=previous['sha256']: raise ValueError('persisted_artifact_hash_mismatch')
                a=read_artifact(path)
                if a['config_fingerprint']!=fp or a['source']!=source|{'text_sha256':digest(source['text'])}:
                    raise ValueError('artifact_source_or_configuration_mismatch')
            else:
                extractor.ledger.reload()
                if any(c['call_id']==call_id for c in extractor.ledger.data['calls']):
                    error='reserved_without_artifact_do_not_resend'
                    a=extractor.build_error(source,run_id=manifest['run_id'],config_fingerprint=fp,errors=[error])
                else:
                    try: a=extractor.extract(source,run_id=manifest['run_id'],config_fingerprint=fp,raw_dir=output/'raw',call_id=call_id)
                    except BudgetStop:
                        a=extractor.build_error(source,run_id=manifest['run_id'],config_fingerprint=fp,errors=['aggregate_budget_blocked'])
                write_json(path,a)
            results.append(dict(dataset_id=source['dataset_id'],chunk_id=source['chunk_id'],path=str(path.resolve()),sha256=digest(path.read_bytes()),state=a['extraction']['state'],item_count=len(a['items'])))
            manifest['results']=results
            manifest['counts']=dict(planned=len(sources),completed=len(results),items=sum(x['item_count'] for x in results),needs_review=sum(x['state']=='needs_review' for x in results),errors=sum(x['state']=='error' for x in results),no_items=sum(x['state']=='no_items' for x in results))
            write_json(manifest_path,manifest)
            if stop_after is not None and len(results)>=stop_after: break
        manifest['ledger_path']=str(extractor.ledger.path.resolve());write_json(manifest_path,manifest)
        return manifest
