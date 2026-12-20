"""Dispatch verified identical inputs to unmodified historical consumer APIs."""
from __future__ import annotations
import json
import os
import subprocess
import sys
from .contracts import validate_artifact,materialize,digest


def invoke_worker(method,text,options,key,embedding_key=None):
    if not key: raise ValueError('explicit_consumer_credential_required')
    env={k:v for k,v in os.environ.items() if not k.endswith(('_API_KEY','_API_TOKEN')) and not k.startswith('LANGFUSE_')}
    env['PYTHON_DOTENV_DISABLED']='1'
    payload=dict(method=method,text=text,options=options,key=key,embedding_key=embedding_key)
    p=subprocess.run([sys.executable,'-m','src.shared_extraction.worker'],input=json.dumps(payload,ensure_ascii=False),text=True,capture_output=True,env=env,timeout=1800)
    if p.returncode: raise RuntimeError('consumer_worker_failed')
    result=json.loads(p.stdout)
    if not result['ok']: raise RuntimeError('consumer_'+result['error_type'])
    return result['output']


def consume(artifact,method,options,*,key,embedding_key=None,invoke=None,inspection=None):
    validate_artifact(artifact)
    from .inspection import validate_binding,effective_decision
    minimal=artifact['schema_version']=='3'
    if minimal:inspection=None
    inspected=validate_binding(artifact,inspection) if inspection is not None else None
    if method not in {'baseline','chain-kg'}: raise ValueError('unknown_consumer')
    if not key: raise ValueError('explicit_consumer_credential_required')
    if 'precomputed_candidates' in options or 'dense_api_key' in options: raise ValueError('unapproved_consumer_input')
    invoke=invoke or invoke_worker; results=[];excluded=[];errors=[];calls=0;candidates=0;llm_calls=0
    source=artifact['source'];top_k=int(options.get('disambiguation_top_k',1));parent_exclusions=[]
    if inspected is not None and inspected['decision']!='approved':
        parent_exclusions.append(dict(scope='parent',parent_chunk_id=source['chunk_id'],model_status=(artifact.get('response') or {}).get('state',artifact['extraction']['state']),effective_eligibility='blocked_needs_review',semantic_decision=inspected['decision'],reasons=inspected['reasons'],reviewer=inspection['reviewer']))
    for item in artifact['items']:
        semantic=dict(decision='unreviewed',effective_eligibility='eligible_structural') if minimal else effective_decision(inspection,item['item_id'])
        model_status=None if minimal else (item.get('proposed_references') or item.get('proposed_quotes') or {}).get('status',item['status'])
        if inspection is not None and semantic['decision']!='approved':
            excluded.append(dict(scope='item',parent_chunk_id=source['chunk_id'],extraction_item_id=item['item_id'],model_status=model_status,structural_status=item['status'],effective_eligibility='blocked_needs_review',semantic_decision=semantic['decision'],reasons=semantic['reasons'],reviewer=inspection['reviewer']));continue
        if not minimal and (item['status']!='ready' or item['kind']!='specified_item'):
            excluded.append(dict(extraction_item_id=item['item_id'],status=item['status'],reasons=item['review_reasons']+item.get('structural_flags',[])));continue
        text,_=materialize(source['text'],item['target_spans']+item['context_spans'])
        envelope=dict(parent_chunk_id=source['chunk_id'],dataset_id=source['dataset_id'],extraction_item_id=item['item_id'],config_fingerprint=artifact['config_fingerprint'],
                      consumer_text=text,consumer_text_sha256=digest(text),downstream_effective_text=text.strip(),downstream_effective_text_sha256=digest(text.strip()),historical_transform='strip_outer_whitespace',model_status=model_status,structural_status='valid' if minimal else item['status'],semantic_decision=semantic['decision'],semantic_approval=semantic['decision']=='approved',effective_eligibility=semantic['effective_eligibility'],inspection_id=inspection['inspection_id'] if inspection else None)
        calls+=1
        try:
            output=invoke(method,text,options,key,embedding_key=embedding_key)
            results.append(envelope|{'output':output})
            candidates+=sum(len(row.get('candidates',[])) for row in output.get('pipeline_result',[]))
            llm_calls+=output.get('token_usage',{}).get('call_count',0)
        except Exception as exc:
            errors.append(envelope|{'error_type':type(exc).__name__})
    if artifact['extraction']['state']=='error': errors.append(dict(parent_chunk_id=source['chunk_id'],error_type='extraction_error',errors=artifact['extraction']['errors']))
    if not artifact['items'] and parent_exclusions:excluded.extend(parent_exclusions)
    approved=inspected is not None and inspected['decision']=='approved' and not excluded and not errors
    return dict(method=method,results=results,excluded=excluded,parent_exclusions=parent_exclusions,errors=errors,partial=bool(excluded or errors or parent_exclusions),semantic_approval=approved,inspection_status=inspected['decision'] if inspected else 'unreviewed',inspection_id=inspection['inspection_id'] if inspection else None,counts=dict(parent_chunks=1,model_structurally_ready_items=len(artifact['items']) if minimal else sum(i['status']=='ready' for i in artifact['items']),processed_items=len(results),excluded_items=sum(row.get('scope','item')=='item' for row in excluded),excluded_parent_chunks=len(parent_exclusions),pipeline_calls=calls,llm_calls=llm_calls,retrieved_candidates=candidates,disambiguation_top_k_per_item=top_k,candidate_limit_per_chunk=calls*top_k))
