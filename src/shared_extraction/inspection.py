"""Generic, source-bound inspection receipts; an empty finding is no approval."""
from __future__ import annotations
import copy
import json
from pathlib import Path
from .contracts import digest,fingerprint,read_artifact,write_json,write_bytes

DECISIONS={'approved','blocked_needs_review','unreviewed'}


def _check_decision(value,reasons):
    if value not in DECISIONS or not isinstance(reasons,list) or any(not isinstance(r,str) or not r.strip() for r in reasons):raise ValueError('invalid_inspection_decision')
    if value!='unreviewed' and not reasons:raise ValueError('explicit_inspection_reason_required')


def _validate_document(doc):
    content={k:v for k,v in doc.items() if k!='inspection_id'}
    if doc.get('schema_version')!='inspection-1' or fingerprint(content)!=doc.get('inspection_id'):raise ValueError('inspection_identity_mismatch')
    author=doc['reviewer']
    if author.get('human_review_performed') is not False or not author.get('agent') or not author.get('review_type'):raise ValueError('inspection_author_required')
    seen=set()
    for entry in doc['artifacts']:
        if entry['artifact_sha256'] in seen:raise ValueError('duplicate_inspection_artifact')
        seen.add(entry['artifact_sha256']);_check_decision(entry['decision'],entry['reasons'])
        ids=set()
        for item in entry['items']:
            if item['item_id'] in ids:raise ValueError('duplicate_inspection_item')
            ids.add(item['item_id']);_check_decision(item['decision'],item['reasons'])
    return doc


def make_receipt(manifest_path,decisions,reviewer):
    manifest_path=Path(manifest_path);manifest=json.loads(manifest_path.read_text());entries=[]
    for record in manifest['results']:
        path=Path(record['path']);a=read_artifact(path);sha=digest(path.read_bytes())
        if sha!=record['sha256'] or a['config_fingerprint']!=manifest['config_fingerprint']:raise ValueError('inspection_source_mismatch')
        supplied=decisions.get(sha,{});decision=supplied.get('decision','unreviewed');reasons=supplied.get('reasons',['no_explicit_semantic_approval']);items=[]
        for item in a['items']:
            given=supplied.get('items',{}).get(item['item_id'])
            if given is None:
                given=dict(decision='blocked_needs_review' if decision=='blocked_needs_review' else 'unreviewed',reasons=reasons if decision=='blocked_needs_review' else ['no_explicit_item_approval'])
            items.append(dict(item_id=item['item_id'],decision=given['decision'],reasons=given['reasons']))
        entries.append(dict(artifact_sha256=sha,artifact_fingerprint=fingerprint(a),config_fingerprint=a['config_fingerprint'],parent_chunk_id=a['source']['chunk_id'],raw_response_sha256=a['extraction']['raw_response_sha256'],decision=decision,reasons=reasons,items=items))
    doc=dict(schema_version='inspection-1',manifest_config_fingerprint=manifest['config_fingerprint'],source_manifest_sha256=digest(manifest_path.read_bytes()),source_manifest_ref=None,reviewer=reviewer,artifacts=entries)
    doc['inspection_id']=fingerprint(doc);return _validate_document(doc)


def attach_receipt(manifest_path,receipt):
    manifest_path=Path(manifest_path);doc=copy.deepcopy(_validate_document(receipt));raw=manifest_path.read_bytes();manifest=json.loads(raw)
    if digest(raw)!=doc['source_manifest_sha256'] or manifest['config_fingerprint']!=doc['manifest_config_fingerprint']:raise ValueError('inspection_manifest_changed')
    folder=manifest_path.parent/'inspection-receipts';folder.mkdir(exist_ok=True)
    source=folder/('source-'+digest(raw)+'.json');write_bytes(source,raw)
    doc['source_manifest_ref']=str(source.resolve());doc['inspection_id']=fingerprint({k:v for k,v in doc.items() if k!='inspection_id'})
    path=folder/(doc['inspection_id']+'.json');write_json(path,doc)
    manifest['inspection_state']='declared';manifest['inspection_receipt']=dict(path=str(path.resolve()),sha256=digest(path.read_bytes()),inspection_id=doc['inspection_id'])
    write_json(manifest_path,manifest);return manifest['inspection_receipt']


def load_inspection(manifest_path,manifest):
    manifest_path=Path(manifest_path);descriptor=manifest.get('inspection_receipt')
    if descriptor is None:
        if manifest.get('inspection_state') or (manifest_path.parent/'inspection-receipts').exists():raise ValueError('inspection_descriptor_missing')
        return None
    try:
        raw=Path(descriptor['path']).read_bytes()
        if digest(raw)!=descriptor['sha256']:raise ValueError('inspection_receipt_hash_mismatch')
        doc=_validate_document(json.loads(raw))
        if doc['inspection_id']!=descriptor['inspection_id'] or doc['manifest_config_fingerprint']!=manifest['config_fingerprint']:raise ValueError('inspection_config_mismatch')
        if doc.get('source_manifest_ref'):
            original=Path(doc['source_manifest_ref']).read_bytes()
            if digest(original)!=doc['source_manifest_sha256']:raise ValueError('inspection_source_manifest_hash_mismatch')
        return dict(document=doc,receipt_sha256=descriptor['sha256'],inspection_id=doc['inspection_id'])
    except (OSError,KeyError,TypeError,ValueError):raise ValueError('inspection_integrity_error') from None


def decision_for_artifact(context,path,artifact):
    if context is None:return None
    sha=digest(Path(path).read_bytes());entry=next((e for e in context['document']['artifacts'] if e['artifact_sha256']==sha),None)
    if entry is None:
        entry=dict(artifact_sha256=sha,artifact_fingerprint=fingerprint(artifact),config_fingerprint=artifact['config_fingerprint'],parent_chunk_id=artifact['source']['chunk_id'],raw_response_sha256=artifact['extraction']['raw_response_sha256'],decision='unreviewed',reasons=['artifact_not_in_receipt'],items=[])
    binding=dict(artifact_sha256=sha,entry=copy.deepcopy(entry),entry_digest=fingerprint(entry),inspection_id=context['inspection_id'],receipt_sha256=context['receipt_sha256'],reviewer=context['document']['reviewer'])
    validate_binding(artifact,binding);return binding


def validate_binding(artifact,binding):
    entry=binding['entry']
    if entry['artifact_sha256']!=binding['artifact_sha256'] or fingerprint(entry)!=binding['entry_digest'] or entry['artifact_fingerprint']!=fingerprint(artifact) or entry['config_fingerprint']!=artifact['config_fingerprint'] or entry['parent_chunk_id']!=artifact['source']['chunk_id'] or entry['raw_response_sha256']!=artifact['extraction']['raw_response_sha256']:raise ValueError('inspection_artifact_binding_mismatch')
    _check_decision(entry['decision'],entry['reasons']);known={i['item_id'] for i in artifact['items']};seen=set()
    for item in entry['items']:
        if item['item_id'] not in known or item['item_id'] in seen:raise ValueError('inspection_item_binding_mismatch')
        seen.add(item['item_id']);_check_decision(item['decision'],item['reasons'])
    return entry


def effective_decision(binding,item_id):
    if binding is None:return dict(decision='unreviewed',reasons=['no_inspection_receipt'],effective_eligibility='structural_only_unreviewed')
    entry=binding['entry']
    if entry['decision']=='blocked_needs_review':return dict(decision='blocked_needs_review',reasons=entry['reasons'],effective_eligibility='blocked_needs_review')
    item=next((i for i in entry['items'] if i['item_id']==item_id),dict(decision='unreviewed',reasons=['no_explicit_item_approval']))
    return dict(decision=item['decision'],reasons=item['reasons'],effective_eligibility='approved_for_experimental_consumption' if item['decision']=='approved' else 'blocked_needs_review')
