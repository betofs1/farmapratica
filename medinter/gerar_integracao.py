# -*- coding: utf-8 -*-
"""
Gera medinter/integracao.json e acrescenta o campo "ean" em medicamentos.json.

Cruza cada princípio ativo da tabela CMED com:
  - Bulário (../bulario/data.js): ficha, categoria de venda, Farmácia Popular
  - Controle Especial (../consultacontrolados/controlados.json): lista da Portaria 344/98, IN 360/2025, GLP-1
  - Interações (../interacoes/medicamentos.json): id para link direto

Rodar depois de cada atualização mensal da CMED:  python gerar_integracao.py
(opcional: caminho do .xlsx da CMED como 1º argumento; padrão = .xlsx mais recente em cmed_cache/)
"""
import json, re, sys, unicodedata
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent

def norm(s):
    s = unicodedata.normalize("NFD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", s).strip()

SAIS_PRE = r"(?:di|tri)?cloridrato|hidrocloreto|bromidrato|(?:di|mono|tri)?fosfato|sulfato|brometo|iodeto|mesilato|besilato|" \
           r"maleato|hemifumarato|fumarato|(?:hemi|bi)?tartarato|acetato|nitrato|citrato|gluconato|succinato|hemissuccinato|" \
           r"estearato|palmitato|valerato|decanoato|propionato|butirato|dipropionato|furoato|oxalato|lactato|" \
           r"tosilato|hiclato|xinafoato|pamoato|embonato|clatrato|cipionato|enantato|undecilato|hidroxibenzoato|" \
           r"carbonato|bicarbonato|cloreto|ascorbato|aspartato|orotato|glicinato|picolinato|levomefolato"
SUF = r"\b(?:de )?(?:sodio|potassio|calcio|magnesio|zinco|ferro|litio|aluminio|meglumina|trometamol|arginina|lisina|" \
      r"sodic[oa]|dissodic[oa]|potassic[oa]|calcic[oa]|magnesic[oa]|ferros[oa]|" \
      r"(?:mono|di|tri|tetra|penta|hexa|hepta|hemi|sesqui)-?h?idratad[oa]|h?idratad[oa]|anidr[oa]|micronizad[oa]|" \
      r"betaciclodextrina|base|racemic[oa])\b"

def base(comp):
    s = norm(comp)
    s = re.sub(r"\(.*?\)", " ", s)
    s = re.sub(r"^[\d\-, ]+", "", s)
    s = re.sub(r"\b(?:" + SAIS_PRE + r") de\b", " ", s)
    for _ in range(3):
        s = re.sub(SUF, " ", s)
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    return re.sub(r"\s+", " ", s).strip()

def chave(componentes):
    b = sorted({base(c) for c in componentes if base(c)})
    return "+".join(b)

# ---------- Bulário ----------
txt = (RAIZ / "bulario" / "data.js").read_text(encoding="utf-8")
i = txt.index("{", txt.index("const MEDICAMENTOS"))
BUL, _ = json.JSONDecoder().raw_decode(txt[i:])

def cat_bulario(f):
    d = f.get("dispensacao") or {}
    if not isinstance(d, dict): d = {"condicoes": str(d)}
    if d.get("controleEspecial"): return "ctrl"
    if d.get("retencaoReceita"): return "ret"
    t = norm(f.get("tipoReceituario"))
    if t.startswith("isento") or t.startswith("mip") or "isento de prescricao" in t[:60]:
        return "mix" if re.search(r"inje|forma[s]? .*(?:sob|com) prescri|depende|exceto|parcial", t) else "mip"
    return "rx"

bul_idx = {}
for bid, f in BUL.items():
    k = chave(re.split(r"\s\+\s|;", f.get("nomeGenerico", "")))
    if k and k not in bul_idx:
        bul_idx[k] = (bid, cat_bulario(f), 1 if f.get("farmaciaPopular") else 0)

# ---------- Controle especial ----------
CT = json.loads((RAIZ / "consultacontrolados" / "controlados.json").read_text(encoding="utf-8"))
PRIOR = ["A1", "A2", "A3", "B1", "B2", "C3", "C2", "C1", "C5", "ANTIMICROBIANO", "GLP1"]
ctrl_idx = {}
for lista in PRIOR:
    for nome in CT["listas"].get(lista, {}).get("substancias", []):
        for parte in re.split(r"\s*\(|\)", nome):
            b = base(parte)
            if len(b) >= 4 and b not in ctrl_idx:
                ctrl_idx[b] = (lista, nome)

exc_idx = {}
for nome, e in (CT.get("excecoes") or {}).items():
    for parte in re.split(r"\s*\(|\)", nome):
        b = base(parte)
        if len(b) >= 4:
            exc_idx[b] = {"t": e.get("tipo"), "r": re.sub(r"\s+[—–-]\s+", ": ", e.get("receita") or ""), "ret": bool(e.get("retencao"))}

# ---------- Interações ----------
INT = json.loads((RAIZ / "interacoes" / "medicamentos.json").read_text(encoding="utf-8"))
int_idx = {}
for m in INT:
    for n in [m.get("nome", ""), m.get("id", "").replace("_", " ")] + list(m.get("aliases") or []):
        for parte in re.split(r"\s*\(|\)", n):
            b = base(parte)
            if len(b) >= 4 and b not in int_idx:
                int_idx[b] = m["id"]

# ---------- CMED ----------
# usa a versão mais recente (a raiz é a que o site lê; cmed_cache/ é a que o proxy_anvisa.py grava)
fontes = [f for f in (AQUI / "medicamentos.json", AQUI / "cmed_cache" / "medicamentos.json") if f.exists()]
MED = json.loads(max(fontes, key=lambda f: f.stat().st_mtime).read_text(encoding="utf-8"))
lista_med = MED["medicamentos"]

saida = {}
sem_bul = 0
for p in sorted({m["principio"] for m in lista_med if m.get("principio")}):
    comps = [c for c in p.split(";") if c.strip()]
    r = {}
    b = bul_idx.get(chave(comps))
    if b:
        r["b"], r["c"], r["fp"] = b
    else:
        sem_bul += 1
    listas = [(ctrl_idx[base(c)], base(c)) for c in comps if base(c) in ctrl_idx]
    if listas:
        listas.sort(key=lambda x: PRIOR.index(x[0][0]))
        (r["l"], r["s"]), bc = listas[0]
        if bc in exc_idx:
            r["x"] = exc_idx[bc]
    if len(comps) == 1 and base(comps[0]) in int_idx:
        r["i"] = int_idx[base(comps[0])]
    if r:
        saida[p] = r

# ---------- EAN (código de barras) ----------
xlsx = Path(sys.argv[1]) if len(sys.argv) > 1 else max((AQUI / "cmed_cache").glob("*.xls*"), key=lambda x: x.stat().st_mtime)
ean_por_reg = {}
icms0 = set()
desvio = [0.0]
try:
    import openpyxl
    wb = openpyxl.load_workbook(xlsx, read_only=True)
    ws = next((wb[n] for n in wb.sheetnames if "pmc" in n.lower() or "lista" in n.lower()), wb.worksheets[-1])
    head = None
    for row in ws.iter_rows(values_only=True):
        if head is None:
            if row and sum(1 for c in row if c is not None) >= 10 and any("EAN" in str(c or "") for c in row):
                head = [norm(c) for c in row]
                c_reg = head.index("registro"); c_ap = next(i for i, h in enumerate(head) if h.startswith("apresenta"))
                c_e = [i for i, h in enumerate(head) if h.startswith("ean")]
                c_i0 = head.index("icms 0%") if "icms 0%" in head else None
                c_p0 = next((i for i, h in enumerate(head) if h.replace(" ", "") == "pmc0%"), None)
                c_p20 = next((i for i, h in enumerate(head) if h.replace(" ", "") == "pmc20%"), None)
            continue
        k = (str(row[c_reg] or "").strip(), str(row[c_ap] or "").strip())
        eans = [re.sub(r"\D", "", str(row[i] or "")) for i in c_e]
        eans = [e for e in eans if len(e) >= 8]
        if eans:
            ean_por_reg[k] = eans
        if c_i0 is not None and norm(row[c_i0]).startswith("sim"):
            icms0.add(k)
        # confere a fórmula usada no site: PMC(ICMS x) = PMC(ICMS 0%) / (1 - x)
        try:
            p0 = float(str(row[c_p0]).replace(".", "").replace(",", ".")); p20 = float(str(row[c_p20]).replace(".", "").replace(",", "."))
            if p0 > 0 and k not in icms0:
                desvio[0] = max(desvio[0], abs(p0 / 0.8 - p20))
        except Exception:
            pass
except Exception as e:
    print("Aviso: EAN não lido:", e)

com_ean = 0
for m in lista_med:
    e = ean_por_reg.get((m.get("registro", "").strip(), m.get("apresentacao", "").strip()))
    if e:
        m["ean"] = e; com_ean += 1
    k = (m.get("registro", "").strip(), m.get("apresentacao", "").strip())
    if k in icms0:
        m["icms0"] = 1
    else:
        m.pop("icms0", None)

dados = json.dumps(MED, ensure_ascii=False, separators=(",", ":"))
(AQUI / "medicamentos.json").write_text(dados, encoding="utf-8")
if (AQUI / "cmed_cache" / "medicamentos.json").exists():
    (AQUI / "cmed_cache" / "medicamentos.json").write_text(dados, encoding="utf-8")

(AQUI / "integracao.json").write_text(json.dumps({
    "_info": "Gerado por gerar_integracao.py a partir do Bulário, Controle Especial e Interações do FarmaPrática.",
    "p": saida}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

tot = len({m["principio"] for m in lista_med})
print(f"Princípios CMED: {tot} | com ficha no Bulário: {tot - sem_bul} | com lista de controle: {sum(1 for v in saida.values() if 'l' in v)} | com link Interações: {sum(1 for v in saida.values() if 'i' in v)}")
print(f"Apresentações isentas de ICMS (coluna ICMS 0%): {len(icms0)} | maior desvio da fórmula PMC 20%: R$ {desvio[0]:.2f}")
print(f"Apresentações com EAN: {com_ean} de {len(lista_med)} (xlsx: {xlsx.name})")
