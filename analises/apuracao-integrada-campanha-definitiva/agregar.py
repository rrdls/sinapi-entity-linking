"""Gera as tabelas e os dados das figuras a partir da matriz individual conferida."""
import csv
import gzip
from collections import Counter, defaultdict
from itertools import pairwise, product
import json
import re
from statistics import mean, median, stdev
from extrair import ARMS, LIMITS, MODELS, TOKEN_FIELDS, WORK, read, save
from estatisticas import stability
from etapas import ROUTES, classify_stage

OUT = WORK / "entrega"
METRIC = ("precision","recall","f1")
STAGES = ("sinapi_class_hit","functional_group_hit","caderno_hit","component_hit")
LOSSES = (*ROUTES,"conflito de atributos observado","recuperação anterior ao pool global","corte global","decisão final","sem caminho no catálogo")


def write(name, rows):
    rows = list(rows)
    if not rows:
        raise ValueError(f"Nenhum registro para {name}")
    keys = list(dict.fromkeys(key for row in rows for key in row))
    with (OUT / f"{name}.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, keys)
        writer.writeheader()
        writer.writerows(rows)


def hit(r):
    return r["outcome"] == "correct"


def available(r):
    return r["first_acceptable_rank"] is not None


def rat(a,b):
    return a/b if b else None


def sd(vals):
    return stdev(vals) if len(vals)>1 else None


def outcome_summary(rows):
    n=len(rows)
    good=sum(map(hit,rows))
    offered=sum(map(available,rows))
    c=Counter(r["outcome"] for r in rows)
    valid=good+c["incorrect"]
    assert n==valid+c["empty"]+c["invalid_output"]
    return dict(n=n,acertos=good,hit_1=rat(good,n),disponiveis=offered,candidate_recall=rat(offered,n),
        validas=valid,incorretas=c["incorrect"],vazias=c["empty"],inadmissiveis=c["invalid_output"],
        acerto_condicionado=rat(good,offered),precisao_validas=rat(good,valid),
        insucessos_com_aceitavel=offered-good,insucessos_sem_aceitavel=n-offered)


def consumption(rows):
    captured=[r for r in rows if r["token_fields"] is not None]
    out=dict(n_com_consumo=len(captured),chamadas_atribuidas=sum(r["calls"] for r in rows),
             chamadas_com_uso=sum(r["calls_with_usage"] for r in rows))
    series={"chamadas":[r["calls"] for r in captured]}
    series.update({field:[r["token_fields"][field] for r in captured] for field in TOKEN_FIELDS})
    for k,vals in series.items():
        out.update({f"{k}_total":sum(vals),f"{k}_media":mean(vals) if vals else None,f"{k}_dp_amostral":sd(vals)})
    return out


def pair_stats(a,b,ids):
    c=Counter((hit(a[i]),hit(b[i])) for i in ids)
    return dict(n=len(ids),ambos=c[True,True],so_kg=c[True,False],so_comparador=c[False,True],
                nenhum=c[False,False],saldo=c[True,False]-c[False,True],delta_pp=100*rat(c[True,False]-c[False,True],len(ids)))


def transitions(a,b,ids):
    c=Counter()
    for i in ids:
        left,right=a[i],b[i]
        x,y=hit(left),hit(right)
        u,v=available(left),available(right)
        identical=left["candidates"]==right["candidates"]
        c.update(dict(ganho_disponibilidade=int(v and not u),perda_disponibilidade=int(u and not v),
            ganho_acerto=int(y and not x),perda_acerto=int(x and not y),listas_iguais=int(identical),
            ganho_lista_igual=int(y and not x and identical),perda_lista_igual=int(x and not y and identical),
            ganho_com_disponibilidade_nos_dois=int(y and not x and u and v),
            perda_com_disponibilidade_nos_dois=int(x and not y and u and v),
            perdeu_algum_codigo=int(bool(set(left["candidates"])-set(right["candidates"])))))
    return dict(c)


def load_matrix():
    matrix=defaultdict(dict)
    for model in MODELS:
        with gzip.open(WORK/f"{model}.jsonl.gz","rt",encoding="utf-8") as f:
            for row in map(json.loads,f):
                key=(model,row["k"],row["arm"])
                assert row["id"] not in matrix[key] and row["model"]==model
                matrix[key][row["id"]]=row
    assert len(matrix)==80
    return matrix


def main():
    OUT.mkdir(exist_ok=True)
    services,entries=map(read,(WORK/"servicos.json",WORK/"entradas.json"))
    ids=sorted(services)
    retained=set(ids)-set(read(WORK/"separacao.json")["excluded"])
    assert len(retained)==840 and len({services[i]["project"] for i in retained})==30
    matrix=load_matrix()
    assert all(set(rows)==set(ids) for rows in matrix.values())
    works=defaultdict(list)
    origins=defaultdict(list)
    classes=defaultdict(list)
    refs=defaultdict(list)
    lengths={i:len(re.findall(r"\w+",entries[i]["text"])) for i in ids}
    for i in ids:
        s=services[i]
        works[s["project"]].append(i)
        origins[s["origin"]].append(i)
        classes[s["sinapi_class"]].append(i)
        refs["unitaria" if len(s["codes"])==1 else "multipla"].append(i)
    assert len(works)==30 and sorted(map(len,origins.values()))==[261,601]
    assert {k:len(v) for k,v in refs.items()}=={"unitaria":351,"multipla":511}
    sizes={}
    for origin, subset in origins.items():
        mid=median(lengths[i] for i in subset)
        for name,keep in (("ate",lambda n:n<=mid),("acima",lambda n:n>mid)):
            sizes[origin,name]=[i for i in subset if keep(lengths[i])]
    write("Tabela-59",[dict(origem=o,faixa=f,mediana=median(lengths[i] for i in origins[o]),n=len(g),
         unitarias=sum(len(services[i]["codes"])==1 for i in g),multiplas=sum(len(services[i]["codes"])>1 for i in g))
         for (o,f),g in sizes.items()])
    aggregates=[]
    condition={}
    for (m,k,a), rows in sorted(matrix.items()):
        x=dict(modelo=m,k=k,metodo=a)|outcome_summary(list(rows.values()))|consumption(list(rows.values()))
        condition[m,k,a]=x
        aggregates.append(x)
    for name in ("matriz-80","Tabela-25","Tabela-35","Tabela-47","Figura-31","Figura-35"):
        write(name,aggregates)
    write("Tabela-31",[r for r in aggregates if r["k"]==15])
    for idx,model in enumerate(MODELS,43):
        write(f"Tabela-{idx}",[r for r in aggregates if r["modelo"]==model])
    best = []
    for model, arm in product((*MODELS, "todos"), (*ARMS, "todos")):
        eligible = [r for r in aggregates if model in ("todos", r["modelo"]) and arm in ("todos", r["metodo"])]
        for metric in ("acertos", "disponiveis"):
            maximum = max(r[metric] for r in eligible)
            best.extend(dict(recorte_modelo=model,recorte_metodo=arm,criterio=metric)|row
                        for row in eligible if row[metric]==maximum)
    write("melhores-condicoes",best)
    write("Figura-33",[r for r in aggregates if r["k"]==15])
    assert sum(r["chamadas_atribuidas"] for r in aggregates)==156945
    assert all(r["n_com_consumo"]==862 and r["chamadas_atribuidas"]==r["chamadas_com_uso"] for r in aggregates)
    cuts={}
    for name,groups in (("origem",origins),("extensao",sizes),("classe",classes),("referencia",refs)):
        cuts[name]=[dict(modelo=m,k=k,metodo=a,recorte="/".join(g) if isinstance(g,tuple) else g)|
            outcome_summary([rows[i] for i in subset])
            for (m,k,a),rows in sorted(matrix.items()) for g,subset in groups.items()]
    write("Tabela-57",cuts["classe"])
    write("Tabela-58",[r for r in cuts["extensao"] if r["k"]==15])
    write("resultados-por-recorte",[dict(tipo=name)|r for name,rs in cuts.items() for r in rs])

    paired,by_work,loo,origin_pairs,length_pairs,ref_pairs,class_pairs,recall_pairs,efficiency,sensitivity=[],[],[],[],[],[],[],[],[],[]
    for m,k,a in product(MODELS,LIMITS,ARMS[1:]):
        x,y=matrix[m,k,"chain-kg"],matrix[m,k,a]
        tags=dict(modelo=m,k=k,comparador=a)
        pair=pair_stats(x,y,ids)
        paired.append(tags|pair)
        work_names=sorted(works)
        ds=[pair_stats(x,y,works[o])["saldo"] for o in work_names]
        ns=[len(works[o]) for o in work_names]
        est=stability(ds,ns,work_names)
        by_work.append(tags|{f"{weight}_{key}":(val if isinstance(val,str) else 100*val)
                             for weight in ("service","work") for key,val in est[weight].items()})
        for work in work_names:
            selected=[j for j in work_names if j!=work]
            remain=[i for j in selected for i in works[j]]
            loo.append(tags|dict(obra_retirada=work,delta_por_obra_pp=mean(100*ds[work_names.index(j)]/len(works[j]) for j in selected))|
                       pair_stats(x,y,remain))
        origin_pairs += [tags|dict(origem=o)|pair_stats(x,y,g) for o,g in origins.items()]
        length_pairs += [tags|dict(origem=o,faixa=f)|pair_stats(x,y,g) for (o,f),g in sizes.items()]
        ref_pairs += [tags|dict(referencia=o)|pair_stats(x,y,g) for o,g in refs.items()]
        class_pairs += [tags|dict(classe=o)|pair_stats(x,y,g) for o,g in classes.items()]
        common=[i for i in ids if available(x[i]) and available(y[i])]
        only_x=[i for i in ids if available(x[i]) and not available(y[i])]
        only_y=[i for i in ids if available(y[i]) and not available(x[i])]
        common_x=sum(hit(x[i]) for i in common)
        common_y=sum(hit(y[i]) for i in common)
        exclusive_x=sum(hit(x[i]) for i in only_x)
        exclusive_y=sum(hit(y[i]) for i in only_y)
        assert common_x-common_y+exclusive_x-exclusive_y==pair["saldo"]
        recall_pairs.append(tags|dict(comum=len(common),so_disponivel_kg=len(only_x),so_disponivel_base=len(only_y),
            nenhum_disponivel=862-len(common)-len(only_x)-len(only_y),acertos_kg_comum=common_x,acertos_base_comum=common_y,
            hit_kg_comum=rat(common_x,len(common)),hit_base_comum=rat(common_y,len(common)),
            listas_iguais_comum=sum(x[i]["candidates"]==y[i]["candidates"] for i in common),
            listas_iguais_total=sum(x[i]["candidates"]==y[i]["candidates"] for i in ids),
            acertos_kg_disponibilidade_exclusiva=exclusive_x,acertos_base_disponibilidade_exclusiva=exclusive_y,
            saldo_comum=common_x-common_y,saldo_exclusivo=exclusive_x-exclusive_y,saldo_total=pair["saldo"],
            parcela_do_saldo_comum=rat(common_x-common_y,pair["saldo"]),
            parcela_do_saldo_exclusivo=rat(exclusive_x-exclusive_y,pair["saldo"])))
        A,B=condition[m,k,"chain-kg"],condition[m,k,a]
        delta_tokens=A["total_tokens_total"]-B["total_tokens_total"]
        efficiency.append(tags|dict(tokens_kg=A["total_tokens_total"],tokens_base=B["total_tokens_total"],
            razao_tokens=rat(A["total_tokens_total"],B["total_tokens_total"]),diferenca_tokens=delta_tokens,
            saldo_acertos=pair["saldo"],tokens_por_acerto_liquido=rat(delta_tokens,pair["saldo"]) if pair["saldo"]>0 else None,
            delta_pp=pair["delta_pp"]))
        test=pair_stats(x,y,sorted(retained))
        sensitivity.append(tags|dict(n_integral=862,n_reduzido=test["n"],saldo_integral=pair["saldo"],saldo_reduzido=test["saldo"],
             delta_integral_pp=pair["delta_pp"],delta_reduzido_pp=test["delta_pp"],variacao_absoluta_pp=abs(test["delta_pp"]-pair["delta_pp"])))
    constructs={
        "Tabela-52":paired,"Tabela-53":by_work,"retirada-obra-a-obra":loo,"Tabela-54":origin_pairs,
        "Tabela-55":length_pairs,"Tabela-56":ref_pairs,"contrastes-por-classe":class_pairs,"Tabela-60":recall_pairs,
        "Tabela-66":efficiency,"Tabela-67":sensitivity,
        "Tabela-26":[x for x in paired if x["k"]==15 and x["comparador"]=="hybrid"],
        "Tabela-27":[x for x in by_work if x["k"]==15],
        "Tabela-28":[x for x in cuts["origem"] if x["k"]==15],
        "Figura-32":[x for x in origin_pairs if x["k"]==15 and x["comparador"]=="hybrid"],
        "Tabela-29":[x for x in length_pairs if x["k"]==15 and x["comparador"]=="dense"],
        "Tabela-30":[x for x in ref_pairs if x["k"]==15 and x["comparador"]=="hybrid"],
        "sensibilidade-80-condicoes":[dict(modelo=m,k=k,metodo=a)|outcome_summary([rows[i] for i in retained]) for (m,k,a),rows in matrix.items()],
    }
    for name, data in constructs.items():
        write(name,data)
    changes, change_across=[],[]
    for m,a in product(MODELS,ARMS):
        for k,l in pairwise(LIMITS):
            changes.append(dict(modelo=m,metodo=a,k_inicial=k,k_final=l)|transitions(matrix[m,k,a],matrix[m,l,a],ids))
    for a,k in product(ARMS[1:],LIMITS):
        c=Counter()
        for i in ids:
            rows=[matrix[m,k,a][i] for m in MODELS]
            sequences={tuple(r["candidates"]) for r in rows}
            sets={frozenset(seq) for seq in sequences}
            c["iguais"]+=len(sequences)==1
            c["so_ordem"]+=len(sequences)>1 and len(sets)==1
            c["codigos_diferentes"]+=len(sets)>1
            c["disponibilidade_divergente"]+=len({available(r) for r in rows})>1
        assert c["iguais"]+c["so_ordem"]+c["codigos_diferentes"]==862
        change_across.append(dict(metodo=a,k=k)|dict(c))
    write("Tabela-61",change_across)
    write("Tabela-62",changes)
    write("sem-acerto-nos-quatro-modelos",[dict(metodo=a,k=k,id=i) for a,k in product(ARMS,LIMITS)
        for i in ids if not any(hit(matrix[m,k,a][i]) for m in MODELS)])
    write("dominancia",[dict(modelo=m,metodo_dominado=b["metodo"],k_dominado=b["k"],metodo_dominante=a["metodo"],k_dominante=a["k"],
        acertos_dominante=a["acertos"],acertos_dominado=b["acertos"],tokens_dominante=a["total_tokens_total"],tokens_dominado=b["total_tokens_total"])
        for m in MODELS for a,b in product([r for r in aggregates if r["modelo"]==m],repeat=2)
        if a["acertos"]>=b["acertos"] and a["total_tokens_total"]<=b["total_tokens_total"]
        and (a["acertos"]>b["acertos"] or a["total_tokens_total"]<b["total_tokens_total"])])
    write("ganho-diferenca-por-k",[dict(modelo=m,comparador=a,k_inicial=k,k_final=l,
        delta_entre_limites_pp=next(x["delta_pp"] for x in paired if (x["modelo"],x["k"],x["comparador"])==(m,l,a))-
        next(x["delta_pp"] for x in paired if (x["modelo"],x["k"],x["comparador"])==(m,k,a)))
        for m,a in product(MODELS,ARMS[1:]) for k,l in pairwise(LIMITS)])
    diagnostics(matrix)
    save(WORK/"sinopse.json",dict(matriz=aggregates,contrastes=paired,estabilidade=by_work,
        recortes_origem=origin_pairs,recortes_extensao=length_pairs,recortes_ref=ref_pairs,
        recall=recall_pairs,listas=change_across,transicoes=changes,eficiencia=efficiency,sensibilidade=sensitivity))


def diagnostics(matrix):
    stages,losses,attribute_details,grouped,ops,exposure,exposure_summary,funnel=[],[],[],[],[],[],[],[]
    for m,k in product(MODELS,LIMITS):
        rows=matrix[m,k,"chain-kg"]
        samples=[r["attributes"] for r in rows.values() if r["attributes"]["tp"]+r["attributes"]["fn"]>0]
        tags=dict(modelo=m,k=k)
        assert len(samples)==509
        stage_hits={f"{field}_n":sum(bool(r["intermediate"][field]["hits"]) for r in rows.values()) for field in STAGES}
        stages.append(tags|dict(n=862)|stage_hits|{f"{f}_tx":n/862 for f,n in stage_hits.items()}|
                      {f"atributos_{field}_macro":round(mean(x[field] for x in samples),4) for field in METRIC})
        excess=[r["attributes"]["fp"] for r in rows.values() if r["attributes"]["tp"]+r["attributes"]["fn"]==0]
        top=[]
        for r in rows.values():
            c=r["attributes_top1"]
            if c["component_top1_correct"] and c.get("attribute_basis")=="top1_component" and c["tp"]+c["fn"]>0:
                top.append(c)
        assert len(excess)==353
        tp,fp,fn=(sum(x[q] for x in samples) for q in ("tp","fp","fn"))
        attribute_details.append(tags|dict(n_principal=509,tp=tp,fp=fp,fn=fn,precisao_micro=rat(tp,tp+fp),recall_micro=rat(tp,tp+fn),
           f1_micro=rat(2*tp,2*tp+fp+fn),mapa_gold_vazio=353,servicos_com_excesso=sum(x>0 for x in excess),
           pares_excedentes=sum(excess),elegiveis_condicionado=len(top))|
           {f"{m_type}_condicionado_macro":round(mean(x[m_type] for x in top),4) if top else None for m_type in METRIC})
        failure=Counter(r["loss"] for r in rows.values() if not hit(r))
        assert sum(failure.values())==862-sum(map(hit,rows.values()))
        losses.append(tags|{name:failure[name] for name in LOSSES}|dict(total=sum(failure.values())))
        grouped.append(tags|dict(selecoes_iniciais=sum(failure[s] for s in ROUTES),
            recuperacao_posterior=sum(failure[s] for s in LOSSES[4:7]),decisao_final=failure["decisão final"],
            sem_rota_inicial=failure["sem caminho no catálogo"],total=sum(failure.values())))
        for step in ROUTES:
            flags=[classify_stage(step,row) for row in rows.values()]
            opportunities,lost,empty=map(sum,zip(*flags))
            funnel.append(tags|dict(etapa=step,chegaram_com_rota=opportunities,perderam_ultima_rota=lost,
                                    perda_selecao_vazia=empty,taxa=rat(lost,opportunities)))
        operation_rows=defaultdict(list)
        for identifier,r in rows.items():
            for step,tokens in r["calls_by_step"]:
                operation_rows[step].append((identifier,tokens))
        operation_total=sum(row["tokens"] for row in rows.values())
        assert operation_total==sum(t for pairs in operation_rows.values() for _,t in pairs)
        for step,pairs in sorted(operation_rows.items()):
            t=sum(v for _,v in pairs)
            ops.append(tags|dict(operacao=step,eventos=len(pairs),servicos=len({i for i,_ in pairs}),
                                 tokens=t,tokens_total=operation_total,participacao=rat(t,operation_total)))
        if k==15:
            for i,r in rows.items():
                for n,branch in enumerate(r["exposure"],1):
                    exposure.append(tags|dict(id=i,ramo=n,caderno=branch["book"],grupo=branch["group"],
                        componente=branch["component"],exposto=bool(branch["codes"]),
                        codigos_multirrotulo="|".join(branch["codes"])))
    for m in (*MODELS,"uniao"):
        subset=[r for r in exposure if m=="uniao" or r["modelo"]==m]
        flagged=[r for r in subset if r["exposto"]]
        exposure_summary.append(dict(modelo=m,ramos=len(subset),ramos_expostos=len(flagged),
            servicos_com_ramo=len({r["id"] for r in subset}),servicos_expostos=len({r["id"] for r in flagged})))
    for name,rows in {
        "Tabela-32":[r for r in stages if r["k"]==15],"Tabela-33":[r for r in losses if r["k"]==15],
        "Tabela-63":stages,"Tabela-64":attribute_details,"Tabela-65":losses,"Figura-34":[r for r in grouped if r["k"]==15],
        "etapas-taxas-de-perda":funnel,"Tabela-49":[r for r in ops if r["k"]==15],"consumo-etapas-todos-limites":ops,
        "exposicao-multirrotulo":exposure,"exposicao-multirrotulo-resumo":exposure_summary,
    }.items():
        write(name,rows)


if __name__=="__main__":
    main()
