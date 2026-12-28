import inspect
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from types import SimpleNamespace
import pytest
from chain_kg import pipeline as p, benchmark_runner as runner


def entries():
    return [dict(classe='INHI', grupo_funcional_id=f'G{i}', caderno=f'BOOK{i}',
                 componente=f'COMP{i}', grupo_funcional_label=f'Group{i}') for i in range(5)]


def test_groups_and_books_keep_all_valid_paths_and_explicit_cap():
    rows = entries()
    groups = [p.FunctionalGroupCandidate(classe='INHI', grupo_funcional_id=r['grupo_funcional_id'], trecho='text') for r in rows]
    invalid = p.FunctionalGroupCandidate(classe='INHI', grupo_funcional_id='INVALID', trecho='text')
    raw = p.FunctionalGroupClassificationResult(groups=groups + [groups[0], invalid])
    assert [g.grupo_funcional_id for g in p._merge_functional_group_results(raw, allowed_groups=rows).groups] == [f'G{i}' for i in range(5)]
    assert len(p._merge_functional_group_results(raw, allowed_groups=rows, top_k=3).groups) == 3
    books = [p.CadernoClassification(caderno=r['caderno'], classe='INHI', grupo_funcional_id=r['grupo_funcional_id'], trecho='text') for r in rows]
    raw_books = p.CadernoClassificationResult(items=books + [books[0], p.CadernoClassification(caderno='INVALID', trecho='text')])
    assert [b.caderno for b in p._filter_caderno_result_by_entries(raw_books, allowed_entries=rows).items] == [f'BOOK{i}' for i in range(5)]
    assert len(p._filter_caderno_result_by_entries(raw_books, allowed_entries=rows, top_k=3).items) == 3


@pytest.mark.parametrize('fn', [p.run_pipeline, p.run_pipeline_with_usage, p.run_pipeline_variants_with_usage, runner.run_benchmark_chunks])
def test_entrypoint_defaults_are_unlimited(fn):
    for name in ('functional_group_top_k', 'caderno_top_k', 'component_top_k'):
        assert inspect.signature(fn).parameters[name].default is None


@pytest.mark.parametrize('fn', [p.run_pipeline, p.run_pipeline_variants_with_usage])
@pytest.mark.parametrize('name', ['functional_group_top_k', 'caderno_top_k', 'component_top_k'])
@pytest.mark.parametrize('value', [0, -1])
def test_invalid_explicit_caps_rejected_before_store(fn, name, value, monkeypatch):
    monkeypatch.setattr(p, 'GraphDBKGStore', lambda *a, **kw: pytest.fail('must reject before store'))
    kwargs = {name: value, 'model_key': 'offline'}
    if fn is p.run_pipeline_variants_with_usage:
        kwargs['limit_candidates_values'] = [15]
    with pytest.raises(ValueError, match=name):
        fn('text', **kwargs)


@pytest.mark.parametrize('variants', [False, True])
@pytest.mark.parametrize('cap,expected', [(None, 5), (3, 3)])
def test_pipeline_preserves_all_components_and_validity(variants, cap, expected, monkeypatch):
    rows = entries()
    monkeypatch.setattr(p, 'GraphDBKGStore', lambda *a, **kw: SimpleNamespace(require_sinapi_classes=lambda: {'INHI': 'test'}))
    monkeypatch.setattr(p, 'classify_sinapi_classes', lambda *a, **kw: p.SinapiClassClassificationResult(classes=[p.SinapiClassCandidate(codigo='INHI', trecho='text')]))
    monkeypatch.setattr(p, 'classify_functional_groups', lambda *a, **kw: p.FunctionalGroupClassificationResult(groups=[p.FunctionalGroupCandidate(classe='INHI',grupo_funcional_id=r['grupo_funcional_id'],trecho='text') for r in rows]))
    monkeypatch.setattr(p, '_caderno_entries_for_functional_groups', lambda *a: rows)
    monkeypatch.setattr(p, 'classify_cadernos_by_functional_group', lambda *a, **kw: p.CadernoClassificationResult(items=[p.CadernoClassification(caderno=r['caderno'],grupo_funcional_id=r['grupo_funcional_id'],trecho='text') for r in rows]))
    monkeypatch.setattr(p, '_component_entries_for_functional_groups', lambda *a: rows)
    comps = [p.ClassComponentResolutionCandidate(caderno=r['caderno'],componente=r['componente'],grupo_funcional_id=r['grupo_funcional_id']) for r in rows]
    monkeypatch.setattr(p, 'resolve_product_components_by_caderno', lambda *a, **kw: SimpleNamespace(component_candidates=comps+[comps[0],p.ClassComponentResolutionCandidate(caderno='INVALID',componente='INVALID')]))
    monkeypatch.setattr(p, 'resolve_product_attributes', lambda *a, **kw: SimpleNamespace(attributes=[],rationale=None))
    seen = []
    def retrieve(**kw):
        seen.append((len(kw['retrieval_inputs']), kw['limit_candidates']))
        return [], [], {}
    monkeypatch.setattr(p, '_retrieve_class_component_branches', retrieve)
    def disambiguate(**kw):
        assert kw['disambiguation_top_k'] == 1
        return None
    monkeypatch.setattr(p, '_disambiguate_class_component_candidates', disambiguate)
    monkeypatch.setattr(p, '_build_class_component_result_item', lambda **kw: kw['component_resolution'])
    kwargs = dict(model_key='offline',component_top_k=cap)
    if variants:
        out = p.run_pipeline_variants_with_usage('text', limit_candidates_values=[5,15], **kwargs)
        assert seen == [(expected,5),(expected,15)]
        assert len(out[15]['pipeline_result'][0]['selected']) == expected
        assert out[15]['pipeline_metadata']['component_top_k'] is cap
    else:
        metadata = {}
        out = p.run_pipeline('text',limit_candidates=15,pipeline_metadata=metadata, **kwargs)
        assert seen == [(expected,15)]
        assert len(out[0]['selected']) == expected
        assert metadata['component_top_k'] is cap
    assert {x['componente'] for x in (out[15]['pipeline_result'][0]['selected'] if variants else out[0]['selected'])} == {f'COMP{i}' for i in range(expected)}


def test_early_stop_keeps_shared_trace_for_every_limit(monkeypatch, tmp_path):
    store = SimpleNamespace(require_sinapi_classes=lambda: {"INHI": "test"})
    monkeypatch.setattr(p, "GraphDBKGStore", lambda *args, **kwargs: store)

    def classify(*args, trace_recorder, **kwargs):
        trace_recorder.steps.append({"step": "classification_sinapi_class", "output": {"classes": []}})
        return p.SinapiClassClassificationResult(classes=[])

    monkeypatch.setattr(p, "classify_sinapi_classes", classify)
    limits = [5, 10, 15, 20, 25]
    recorders = {
        k: p.LocalTraceRecorder(trace_id=f"test-{k}", trace_path=tmp_path / f"k{k}.json")
        for k in limits
    }
    result = p.run_pipeline_variants_with_usage(
        "text", limit_candidates_values=limits, trace_recorders_by_limit=recorders,
    )

    assert all(result[k]["pipeline_result"] for k in limits)
    assert all(recorders[k].steps == recorders[5].steps for k in limits)
    assert recorders[5].steps[0]["step"] == "classification_sinapi_class"


def test_stage_defaults_keep_fifth_valid_option(monkeypatch):
    rows = entries()
    monkeypatch.setattr(p, '_functional_groups_for_classes', lambda *a: rows)
    monkeypatch.setattr(p, '_format_caderno_entries_with_scopes', lambda *a: 'catalogue')
    monkeypatch.setattr(p, 'get_llm', lambda *a, **kw: SimpleNamespace(with_structured_output=lambda schema, *, include_raw: None))
    def invoke(*a, **kw):
        if kw['step'] == 'functional_group_classification':
            assert kw['metadata']['functional_group_top_k'] is None
            return p.FunctionalGroupClassificationResult(groups=[p.FunctionalGroupCandidate(classe='INHI',grupo_funcional_id=r['grupo_funcional_id'],trecho='text') for r in rows])
        assert kw['metadata']['caderno_top_k'] is None
        return p.CadernoClassificationResult(items=[p.CadernoClassification(caderno=r['caderno'],grupo_funcional_id=r['grupo_funcional_id'],trecho='text') for r in rows])
    monkeypatch.setattr(p, '_invoke_structured', invoke)
    product = p.TextualProduct(product_text='text', source_excerpt='text')
    result = p.classify_functional_groups(product,sinapi_class_codes=['INHI'],model_key='offline',kg_store=None)
    assert [g.grupo_funcional_id for g in result.groups] == [f'G{i}' for i in range(5)]
    result = p.classify_cadernos_by_functional_group(product,caderno_entries=rows,model_key='offline',kg_store=None)
    assert [b.caderno for b in result.items] == [f'BOOK{i}' for i in range(5)]


@pytest.mark.parametrize('module,argv,entry', [(p,['cli','text'],'run_pipeline'), (runner,['cli','--model','offline','--chunks','dummy.jsonl','--gold','dummy.json'],'run_benchmark_chunks')])
@pytest.mark.parametrize('explicit', [False,True])
def test_cli_defaults_and_historical_switches(module, argv, entry, explicit, monkeypatch):
    calls=[]
    monkeypatch.setattr(module,entry,lambda *a,**kw: calls.append(kw) or [])
    if explicit:
        argv=argv+['--functional-group-top-k','3','--caderno-top-k','3','--component-top-k','3']
    monkeypatch.setattr(sys,'argv',argv)
    module.main()
    assert len(calls)==1
    for name in ('functional_group_top_k','caderno_top_k','component_top_k'):
        assert calls[0][name] == (3 if explicit else None)
    assert calls[0]['disambiguation_top_k']==1
