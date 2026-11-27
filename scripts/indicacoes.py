"""Prepara os dados do painel de indicações de emendas de comissão (2025).

Entradas: 1-Consolidado-CD.xlsx, 1-Consolidado-SF.xlsx (indicações), docs.parquet e emendas.parquet (base de emendas),
api/*.json (APIs abertas da Câmara e do Senado; malha de UFs do IBGE).
Saídas em ./site/data: indicacoes.csv, parlamentares.csv, emendas.csv, br_uf.json
"""
import glob, json, os, re, sys, unicodedata
import duckdb
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
XL_CD, XL_SF, WORK = sys.argv[1], sys.argv[2], sys.argv[3]
OUT = os.path.join(HERE, "site", "data")
os.makedirs(OUT, exist_ok=True)

def norm(s):
    s = unicodedata.normalize("NFD", str(s or "")).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", s.upper()).strip()

def titulo(s):
    pequenas = {"de", "da", "do", "das", "dos", "e", "a", "o", "à", "ao", "em", "para", "no", "na"}
    w = str(s).strip().lower().split()
    return " ".join(x if (i and x in pequenas) else x[:1].upper() + x[1:] for i, x in enumerate(w))

COMISSAO = {
    "5006": ("Câmara", "Esporte"), "5007": ("Câmara", "Turismo"), "5010": ("Câmara", "Agricultura"),
    "5023": ("Câmara", "Desenvolvimento Urbano"), "5041": ("Câmara", "Saúde"),
    "5048": ("Câmara", "Integração Nacional e Desenv. Regional"),
    "6006": ("Senado", "Assuntos Sociais"), "6011": ("Senado", "Desenv. Regional e Turismo"),
    "6012": ("Senado", "Agricultura e Reforma Agrária"),
}
ACAO = {
    "2E89": "Atenção primária à saúde (custeio)", "2E90": "Atendimento hospitalar e ambulatorial (custeio)",
    "8535": "Unidades de atenção especializada", "8581": "Rede de atenção primária",
    "00SX": "Desenvolvimento sustentável local", "00SL": "Infraestrutura esportiva", "20JP": "Esporte, lazer e inclusão",
    "10V0": "Infraestrutura turística", "20Y3": "Promoção do turismo", "21FN": "Turismo sustentável",
    "00T1": "Qualificação viária urbana", "20ZV": "Fomento agropecuário",
}
MOD = {"40": "Prefeitura", "41": "Fundo municipal", "30": "Governo estadual", "31": "Fundo estadual",
       "50": "Entidade sem fins lucrativos", "90": "Aplicação direta", "71": "Consórcio público"}

cd = pd.read_excel(XL_CD, dtype=str)
sf = pd.read_excel(XL_SF, dtype=str)
cd = cd.rename(columns={"Número da Indicação": "id"})
sf = sf.rename(columns={"Nº da Indicação": "id"})
cols = ["id", "EMENDA", "Cod. Parlamentar", "Parlamentar Solicitante", "Cod. Ação", "Favorecido", "CNPJ", "UF", "Município", "GND", "Mod", "Valor Indicado", "Observação"]
ind = pd.concat([cd[cols].assign(casa="Câmara"), sf[cols].assign(casa="Senado")], ignore_index=True)
ind.columns = ["id", "emenda", "cod_parl", "parlamentar", "acao", "favorecido", "cnpj", "uf", "municipio", "gnd", "mod", "valor", "obs", "casa"]
ind["valor"] = pd.to_numeric(ind["valor"]).fillna(0)
ind["cnpj"] = ind["cnpj"].str.replace(r"\D", "", regex=True)
ind["codigo"] = "2025" + ind["emenda"]
ind["cancelada"] = ind["obs"].fillna("").str.upper().str.contains("CANCELADA").astype(int)
ind["com"] = ind["emenda"].str[:4]
ind["municipio"] = ind["municipio"].map(norm)
ind["favorecido"] = ind["favorecido"].fillna("").str.strip().map(lambda s: titulo(s) if s.isupper() or s.islower() else s)
ind["pid"] = ind["casa"].str[0] + ind["cod_parl"]

# --- parlamentares: partido, UF e foto pelas APIs abertas -------------------------------------
api = os.path.join(HERE, "api")
dep_atual = [x for f in sorted(glob.glob(f"{api}/atual_*.json")) for x in json.load(open(f, encoding="utf8"))["dados"]]
dep_leg = [x for f in sorted(glob.glob(f"{api}/dep_*.json")) for x in json.load(open(f, encoding="utf8"))["dados"]]
dep = {}
for x in dep_leg + dep_atual:  # atual por último: prevalece o partido de hoje
    dep.setdefault(norm(x["nome"]), {})[x["siglaUf"]] = (x["nome"], x["siglaPartido"], x["siglaUf"], x["urlFoto"])
def sen_lista(fn, path):
    d = json.load(open(f"{api}/{fn}", encoding="utf8"))
    for k in path: d = d[k]
    return d if isinstance(d, list) else [d]
sen = {}
for p in sen_lista("sen_57.json", ["ListaParlamentarLegislatura", "Parlamentares", "Parlamentar"]) + \
         sen_lista("sen_atual.json", ["ListaParlamentarEmExercicio", "Parlamentares", "Parlamentar"]):
    i = p["IdentificacaoParlamentar"]
    rec = (i.get("NomeParlamentar"), i.get("SiglaPartidoParlamentar"), i.get("UfParlamentar"), i.get("UrlFotoParlamentar", "").replace("http://", "https://"))
    for k in (i.get("NomeCompletoParlamentar"), i.get("NomeParlamentar")):
        if k: sen[norm(k)] = rec

# UF do autor pelo código orçamentário (quando o nome bate em mais de uma UF)
cod_uf = {}
for f in glob.glob(os.path.expanduser("~/Documents/GitHub/airflow-emendas/dags/scripts/API2REL/xlsx_codigo_orcamento_*/*.xlsx")):
    t = pd.read_excel(f, dtype=str)
    t["cod"] = t["Emenda (Número/Ano)"].str[:4]
    for cod, uf in t.sort_values("Emenda (Número/Ano)").groupby("cod")["Autor (UF)"].last().items():
        cod_uf[cod] = uf

parl = []
for (pid, casa, cod, nome), _ in ind.groupby(["pid", "casa", "cod_parl", "parlamentar"]):
    n = norm(nome); rec = None
    if casa == "Câmara":
        cands = dep.get(n, {})
        if not cands:
            cands = {k2: v for k, d in dep.items() if n in k or k in n for k2, v in d.items()} if len(n) > 6 else {}
        rec = cands.get(cod_uf.get(cod)) or (list(cands.values())[-1] if cands else None)
    else:
        rec = sen.get(n) or next((v for k, v in sen.items() if k.startswith(n + " ")), None)             or next((v for k, v in sen.items() if n.split()[0] == k.split()[0] and n.split()[-1] == k.split()[-1]), None)
    lid = {"PARTIDO LIBERAL": "PL", "PROGRESSISTAS": "PP", "UNIAO BRASIL": "UNIÃO", "AVANTE": "AVANTE", "PODEMOS": "PODE",
           "PT": "PT", "PSD": "PSD", "MDB": "MDB", "REPUBLICANOS": "REPUBLICANOS", "PSB": "PSB", "PDT": "PDT"}
    if n.startswith("LIDERANCA"):
        sigla = next((v for k, v in lid.items() if n.endswith(k)), "")
        parl.append({"pid": pid, "casa": casa, "nome": titulo(nome), "partido": sigla, "uf_parl": "", "foto": ""}); continue
    nome_exib = rec[0] if rec else titulo(nome)
    parl.append({"pid": pid, "casa": casa, "nome": nome_exib, "partido": rec[1] if rec else "", "uf_parl": (rec[2] if rec else "") or cod_uf.get(cod, ""), "foto": rec[3] if rec else ""})
parl = pd.DataFrame(parl).drop_duplicates("pid")
print("parlamentares:", len(parl), "sem partido:", (parl.partido == "").sum())
print(parl[parl.partido == ""].head(20).to_string())

# --- execução: empenho e pagamento ao CNPJ indicado, na mesma emenda --------------------------
con = duckdb.connect()
con.execute(f"""CREATE TABLE dd AS SELECT codigo_emenda codigo, regexp_replace(cnpj_cpf_favorecido, '[^0-9]', '', 'g') cnpj,
  sum(try_cast(valor_empenhado AS DOUBLE)) emp, sum(try_cast(valor_pago AS DOUBLE)) pago
  FROM '{WORK}/docs.parquet' WHERE codigo_emenda IN (SELECT DISTINCT '2025' || emenda FROM ind) GROUP BY 1, 2""")
con.register("indv", ind[["codigo", "cnpj", "valor", "cancelada"]].reset_index())
pr = con.execute("""WITH a AS (SELECT *, sum(valor) FILTER (WHERE cancelada = 0) OVER (PARTITION BY codigo, cnpj) tot FROM indv)
  SELECT a.index, CASE WHEN a.cancelada = 0 AND a.tot > 0 THEN coalesce(dd.emp, 0) * a.valor / a.tot ELSE 0 END emp,
                  CASE WHEN a.cancelada = 0 AND a.tot > 0 THEN coalesce(dd.pago, 0) * a.valor / a.tot ELSE 0 END pago,
                  (dd.cnpj IS NOT NULL)::INT achou
  FROM a LEFT JOIN dd ON dd.codigo = a.codigo AND dd.cnpj = a.cnpj""").df().set_index("index").sort_index()
ind = ind.join(pr)
print("indicado:", ind.valor.sum() / 1e9, "empenhado ao CNPJ:", ind.emp.sum() / 1e9, "pago:", ind.pago.sum() / 1e9)

em = con.execute(f"""SELECT codigo_emenda codigo, try_cast(valor_empenhado AS DOUBLE) empenhado,
  try_cast(valor_pago AS DOUBLE) + try_cast(valor_rap_pagos AS DOUBLE) pago FROM '{WORK}/emendas.parquet'
  WHERE codigo_emenda IN (SELECT DISTINCT '2025' || emenda FROM ind)""").df()
emdf = ind.groupby(["codigo", "com", "casa", "acao"], as_index=False).agg(indicado=("valor", "sum")).merge(em, on="codigo", how="left")
emdf["comissao"] = emdf["com"].map(lambda c: COMISSAO[c][1])
emdf["acao_nome"] = emdf["acao"].map(ACAO)
emdf[["codigo", "casa", "comissao", "acao", "acao_nome", "indicado", "empenhado", "pago"]].round(2).to_csv(f"{OUT}/emendas.csv", index=False)

# --- saída compacta por indicação -------------------------------------------------------------
ind["comissao"] = ind["com"].map(lambda c: COMISSAO[c][1])
ind["mod_nome"] = ind["mod"].map(MOD).fillna("Outra")
ind["gnd_nome"] = ind["gnd"].map({"3": "Custeio", "4": "Investimento"}).fillna("Outro")
out = ind[["id", "casa", "pid", "comissao", "acao", "uf", "municipio", "favorecido", "cnpj", "mod_nome", "gnd_nome", "valor", "cancelada", "emp", "achou"]].copy()
out[["emp"]] = out[["emp"]].round(0).astype("int64")
out["valor"] = out["valor"].round(2)
out.to_csv(f"{OUT}/indicacoes.csv", index=False)
parl.to_csv(f"{OUT}/parlamentares.csv", index=False)

UF_COD = {"11": "RO", "12": "AC", "13": "AM", "14": "RR", "15": "PA", "16": "AP", "17": "TO", "21": "MA", "22": "PI", "23": "CE", "24": "RN",
          "25": "PB", "26": "PE", "27": "AL", "28": "SE", "29": "BA", "31": "MG", "32": "ES", "33": "RJ", "35": "SP", "41": "PR", "42": "SC",
          "43": "RS", "50": "MS", "51": "MT", "52": "GO", "53": "DF"}
g = json.load(open(f"{api}/br_uf.json", encoding="utf8"))
for f in g["features"]:
    f["properties"] = {"uf": UF_COD[f["properties"]["codarea"]]}
    def rnd(c): return [rnd(x) for x in c] if isinstance(c[0], list) else [round(c[0], 3), round(c[1], 3)]
    f["geometry"]["coordinates"] = rnd(f["geometry"]["coordinates"])
    # d3-geo espera anel externo no sentido horário e furos no anti-horário
    def area(r): return sum(r[i][0] * r[i + 1][1] - r[i + 1][0] * r[i][1] for i in range(len(r) - 1)) / 2
    def fix(poly): return [ring if (area(ring) < 0) == (k == 0) else ring[::-1] for k, ring in enumerate(poly)]
    gm = f["geometry"]
    gm["coordinates"] = fix(gm["coordinates"]) if gm["type"] == "Polygon" else [fix(pl) for pl in gm["coordinates"]]
json.dump(g, open(f"{OUT}/br_uf.json", "w", encoding="utf8"), separators=(",", ":"))
for f in sorted(os.listdir(OUT)):
    print(f, os.path.getsize(os.path.join(OUT, f)))

# logos dos partidos (Wikipédia; Câmara quando não há) — usados também como imagem das lideranças
logos = json.load(open(f"{api}/logos.json", encoding="utf8"))
pd.DataFrame([{"partido": k, "logo": v} for k, v in logos.items()]).to_csv(f"{OUT}/partidos.csv", index=False)
print("partidos.csv", len(logos))
