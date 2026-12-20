"""Consumer subprocess: disable dotenv and bind only explicitly supplied keys."""
from __future__ import annotations
import contextlib
import importlib
import io
import json
import os
import sys


def configure(payload):
    if not payload.get('key'): raise ValueError('explicit_consumer_credential_required')
    os.environ['PYTHON_DOTENV_DISABLED']='1'
    for name in list(os.environ):
        if name.endswith(('_API_KEY','_API_TOKEN')) or name.startswith('LANGFUSE_'):
            os.environ.pop(name,None)
    # Model registry is read only after dotenv has been disabled.
    from pathlib import Path
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from config.models import MODELS
    options=payload.get('options',{});model_key=options.get('model_key','gpt-5.4-nano')
    provider=MODELS[model_key]['provider']
    variable={'openai':'OPENAI_API_KEY','openrouter':'OPENROUTER_API_KEY','ollama':'OLLAMA_API_KEY'}[provider]
    os.environ[variable]=payload['key']
    if options.get('dense_provider','ollama')!='ollama' and not payload.get('embedding_key'):
        raise ValueError('explicit_embedding_credential_required')


def run(payload):
    payload=dict(payload);payload['options']=dict(payload.get('options',{}))
    payload['options'].setdefault('model_key','gpt-5.4-nano')
    configure(payload)
    method=payload['method'];options=dict(payload['options'])
    if 'precomputed_candidates' in options: raise ValueError('chunk_candidates_forbidden')
    if payload.get('embedding_key'): options['dense_api_key']=payload['embedding_key']
    module={'baseline':'semantic_baseline.pipeline','chain-kg':'chain_kg.pipeline'}[method]
    # Native progress messages are intentionally not part of the machine protocol.
    with contextlib.redirect_stdout(io.StringIO()):
        pipeline=importlib.import_module(module)
        return pipeline.run_pipeline_with_usage(payload['text'],**options)


def main():
    payload=json.loads(sys.stdin.read())
    try: result=dict(ok=True,output=run(payload))
    except Exception as exc: result=dict(ok=False,error_type=type(exc).__name__)
    encoded=json.dumps(result,ensure_ascii=False,default=str)
    for key in [payload.get('key'),payload.get('embedding_key')]:
        if key: encoded=encoded.replace(key,'[REDACTED]')
    print(encoded)


if __name__=='__main__': main()
