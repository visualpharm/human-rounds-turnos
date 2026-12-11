#!/usr/bin/env python3
"""build_given_names.py - regenerates the given-names -> sex dictionary.

    python3 scripts/build_given_names.py --renaper-dir <dir with the two CSVs> [--check]

Writes, from one source, both consumers of the rule:

- app/core/given_names.json            (read by app/core/given_names.py)
- static/platform/given-names.mjs      (the same data plus the same rule, for the forms)

SOURCE (open, citable): RENAPER «Nombres propios en Argentina», datos.gob.ar,
licence Creative Commons Attribution 4.0 (CC-BY 4.0), the 2012-2024 files
  https://datosabiertos.renaper.gob.ar/nombres_propios_frecuentes_anio_sexo_provincia_2012_2024.csv
      (name, year, province, SEX, births: the names that make the top of each
      province and year; 169 names)
  https://datosabiertos.renaper.gob.ar/nombres_propios_provincia_anio_2012_2024.csv
      (name, year, province, births: every name given, 14,9k names, NO sex)
How the sex of a name is decided, strongest first:
 1. RENAPER's own sex column (the 169 frequent names).
 2. A name RENAPER registered at least MIN_BIRTHS times that ends in -a is
    female, in -o male, except the reviewed exceptions below (Luca, Bautista,
    Rocio, Consuelo...).
 3. A name that ends in a consonant or another vowel only when it is in the
    hand-reviewed lists below (Andres, Carlos, Mercedes, Beatriz...).
 4. A hand-reviewed list of classic adult names that the 2012-2024 births no
    longer carry (Nelida, Hilda, Ramona, Norberto...).
A name that is given to both sexes is in UNISEX: «recognized, ambiguous», the
rule skips it. Compound given names are split in tokens by the rule.
"""
import argparse
import csv
import collections
import json
import os
import re
import sys
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT_JSON = os.path.join(ROOT, "app", "core", "given_names.json")
OUT_MJS = os.path.join(ROOT, "static", "platform", "given-names.mjs")
MIN_BIRTHS = 25

# Given to both sexes (or ambiguous enough to ask): never decides.
UNISEX = set("""ariel alex alexis cruz trinidad jordan noel yael ali lian loan andrea sasha mika kim
sami dakota noa nikita ale luz_m rosario lucero jose_m maxi manu fran dani nico juanfer ilan
milan sol_m gael_x aime andy charlie alexi alexei ayelen_m ezra eden eli kai jan jade kaden jean
yami brian_x morgan rio nahir_x ashley taylor lee joy robin bell cielo_x paris""".split())
UNISEX = {n for n in UNISEX if "_" not in n}

# -a / -o names of the other sex than their ending says.
MALE_EXC = set("""luca lucca nicola bautista batista baustista joshua josua yoshua jhosua borja mustafa
gianluca gianlucca luka rafa atahualpa tobia jeremia geremia isaia josia jesua yehuda iehuda numa
matia matias_ tobias_ joa jona jonas_ anbal""".split())
FEMALE_EXC = set("""rocio amparo milagro charo consuelo rosarito socorro pilar_ carmelita lupita""".split())

# Consonant (or other) endings, reviewed by hand.
MALE_OTHER = set("""
elias aaron andres joel javier tobias ivan luis damian axel carlos miguel alan ulises nehemias natanael isaac
emmanuel esteban thomas rafael kevin adrian miqueas jonathan cristian vicente marcos brandon fabian misael nehuen
jorge ramon oscar brian gaston hernan demian abel aron eliel victor yair cesar braian junior adriel hector gian
ruben german erick owen felix iker baltazar dominic erik omar caleb samir yoel efrain nathanael yamil gaspar eloy
milton enrique geremias walter abraham amir raul yahir josias fermin jonatan joan derek vladimir eitan denis
blas eric ethan william anthony johan nestor michael xavier moises aquiles leonidas israel fidel rene cristobal
ibrahim michel nathan anibal santos edgar paul nahum saul nelson adan cristopher bernabe nicanor karim eleazar said
mathias christopher williams evan imanol roque cristofer christian amador james jeremy enoc zacarias natan jacob
silvestre max adam jean edwin john steven osmar isac richard ryan jaime alcides lukas erwin dimitri
daniel jose juan martin manuel gabriel joaquin agustin sebastian nicolas tomas lucas matias ezequiel emanuel
santiago benjamin bruno thiago lautaro nahuel ian gael enzo mateo leon fausto genaro lisandro lionel leonel
simon valentin ignacio maximiliano maximo luciano pedro pablo diego facundo franco gonzalo rodrigo ramiro
francisco fernando federico leandro eduardo alberto alfredo roberto mario hugo julio sergio ricardo guillermo
marcelo mauricio norberto osvaldo horacio ruben nestor rolando ernesto armando claudio dario gustavo oscar
cristian marcos mariano adolfo anselmo atilio aldo alejandro antonio ariel_ amadeo ambrosio anastasio
bartolomeo benito bernardo braulio calixto camilo candido casimiro celestino cesar clemente cornelio cristobal
dante delfor demetrio domingo edgardo edmundo eliseo emilio eusebio evaristo ezequiel fabio feliciano felipe
florencio fortunato gerardo gregorio gilberto hipolito humberto isidro ismael italo jacinto jeronimo
jesus justo lazaro leonardo leopoldo lorenzo lucio marcial marco mariano martiniano maximo nelson nicasio
octavio orlando ovidio patricio paulino rodolfo rogelio romeo rosendo salvador samuel santino saturnino
segundo severo silvio simon teodoro tiburcio timoteo toribio tomas ubaldo valentino venancio vicente
victorio virgilio wenceslao zacarias
walter wilfredo yamil nicolas ever eder elmer edison edwin darwin dilan_ elvis fredy freddy hans henry ismael
jhon jhonatan johnny jonas kevin kenneth klaus kurt leo luca marlon maxi_ nelson noah oliver omar otto
pascual pierre rafael ramses raimundo regino reinaldo renato rene reyes roque ruben samuel saul sixto
stefan teo thiago tobias tristan uriel vidal wilson xavier yamil zenon
""".split())
MALE_OTHER = {n for n in MALE_OTHER if not n.endswith("_")}

FEMALE_OTHER = set("""
ailin mailen sol celeste naomi lourdes yazmin isabel geraldine nahir angeles yasmin maylen yoselin melody araceli
berenice yael_ ines selene chloe evelyn beatriz ruth amelie felicitas alison damaris liz joselin melany melani
aime salome denise mercedes melanie dulce monserrat natali yanet jasmin sharon ashley_ nahomi sarai cristal
thais michelle denisse avril marisol iris dafne nair jade marlene maiten nayeli nataly evelin cloe irene sarah
jacqueline mayte irupe maribel karen mariel hannah esther ester rubi jennifer janet katherine ingrid ameli
judith jaqueline kimberly amber anabel edith marlen gisel aleli wendy lizeth charlotte tais isis britany
jenifer emilce eunice loreley mabel helen britt brittany areli giselle celene joselyn raquel murian muriel leonor
yaquelin megan sarahi allison desiree eileen matilde magaly montserrat lizbeth abby amancay dominique emili
yenifer liberdad libertad madeleine carmen astrid tiffany amy dolores emilse nazly malen shirley lisette
mariam madeline nazli evangeline yamile eimy danae elisabeth aimee nicolle rut sophie marilyn catherine
alumine ivonne lis claribel leire joseline shantal ashly yaneth madelaine lisbeth melodi maricel angie flor
arely maylin miriam micol haydee betsabe merlin jaquelin marisel nancy lurdes marilin miley yamileth
natividad nazareth yoseli alin emely leah analuz yoselyn britani yarely charis mar_ janeth adeline anahir
aline julieth ruby amely ivon lucy chantal nasly lilian nadine estefani leslie brigitte aileen stephanie
gladys yamilet anais amaris celine rose geraldin jackeline lisset katerin desire nahomy mailyn scarlett
marilu meredith nazaret mirian nadin jezabel sherlyn katerine concepcion khloe elaine stefany yoseline
lisbet cristel arelis adele auriazul madelyn daenerys adalis adaluz mei darlene carol fanny aracely tamar
alis cindy jazlyn jeanette sherazade keidy gisele abigahil marie penelope aynelen lesly maggie madisson
gisell amarilis nieves evolet grisel berenise cristal glad gladis erin merit margot heidi julieta juliet
malu nathalie mel isabelle leilani yocelin mary emilie berlin caroline gissel akemi daisy mishell nelly
eliane jocelin karol aide annie judit madelin alhelio saori vivian janelle caren ariadne
lupe mirta nelida hilda olga norma susana graciela ramona rosa elsa zulema ofelia haydee ester nilda
amparo_ ana maria carmen encarnacion dolores pilar mercedes soledad milagros luz paz lujan itati noemi
nicol nicole emily noelia soraya yolanda sonia berta lidia irma delia adela nora clelia herminia justina
eulalia emma ema martha marta edith edit ines luisa lucia marisa liliana patricia silvia monica veronica
sandra mabel gladys miriam mirna griselda rosario_ ruth sara sarah selva tamara teresa tomasa ursula
vilma viviana yesica jesica yanina zulma
elizabeth beatriz inez ingrid rebeca rachel ruth lis liz jazmin yamila micaela
""".split())
FEMALE_OTHER = {n for n in FEMALE_OTHER if not n.endswith("_")}

# Classic adult names the 2012-2024 births no longer carry.
ADULT_F = set("""
nelida norma hilda ramona olga mirta susana graciela rosa elsa zulema ofelia haydee nilda celia clara
lidia irma delia adela nora clelia herminia justina eulalia emilce estela esther etelvina eugenia fabiana
felisa filomena francisca gabriela gloria griselda hortensia ilda ida juana josefa leticia lilia lila
lucrecia magdalena margarita marcela marina marisa marta matilde mercedes mirna monica nancy natalia
norberta nydia ofelia olinda paulina perla petrona rafaela raquel regina reina rita rosalia rosana
roxana rufina sabina sara silvana silvia sofia sonia tamara teodora teresa tomasa valeria vanesa
veronica victoria vilma viviana yolanda zunilda alicia amalia analia andrea_ angela angelica antonia
aurora aurelia azucena barbara beatriz benita blanca candelaria carina carla carlota carmela carmen
cecilia claudia cristina daniela dina dora edit elba elena eliana elisa elvira emilia enriqueta ernestina
estefania fatima felicitas fernanda flavia florencia francisca gisela gladis gracia hebe herminia
ines irene isabel jorgelina julia juliana karina laura lucia luisa lorena lourdes lujan luna mabel
magali manuela marcela margot maria mariana mariela marilina maristela marlene martha melina mirian
miriam mirta mónica moni nadia natividad nilda noemi noelia nora olga pamela patricia paula pia
rebeca rocio romina rosalia rosario ruth sandra sarita selva sheila soledad stella tania tatiana
teresita ursula vanina vera victoria violeta virginia vivian walkiria yamila yanina zoe
susy marcela graciela noemi mabel maite dolores amelia cleofe celestina eloisa ernestina fortunata
genoveva hermelinda inocencia irene leonor lucinda mafalda nieves olimpia otilia pastora petronila
rosaura sabina telma trinidad_ valentina victorina
""".split())
ADULT_F = {n for n in ADULT_F if not n.endswith("_")}

ADULT_M = set("""
norberto ramon raul ruben osvaldo oscar nestor hector horacio humberto ismael isidoro jacinto jorge julio
juvenal laureano lazaro leandro leonardo lisandro lucio luis marcelo marcial marcos mario mauricio
maximo miguel nicolas norman octavio orlando pablo pascual patricio pedro rafael ramiro reinaldo
ricardo roberto rodolfo rogelio roque salvador santiago sergio silvio simon tadeo teodoro tomas
valentin vicente victor walter wilfredo zacarias alberto aldo alfredo amado angel anibal antonio
armando arturo atilio benito bernardo bruno carlos cesar claudio clemente cristobal dante dario
david delfor demetrio domingo edgardo eduardo emilio enrique ernesto esteban eugenio ezequiel
fabian federico felipe felix fermin fernando florentino francisco gabriel gaspar gerardo german
gerardo gilberto gonzalo gregorio guido guillermo gustavo hernan hipolito hugo ignacio isaac ivan
jaime javier jeronimo jesus joaquin jose juan lautaro lorenzo luciano manuel marcelino martin
mateo maximiliano natalio nelson nicanor osmar pancho patricio paulino primitivo prudencio
ramon rene reynaldo rolando romulo rosendo sabino saul segundo severino silvestre tiburcio
timoteo toribio ubaldo valerio venancio vidal virgilio wenceslao
""".split())

PARTICLES = set("de del la las los el y e san santa da do di".split())


def fold(text):
    t = unicodedata.normalize("NFKD", str(text or ""))
    t = "".join(c for c in t if not unicodedata.combining(c))
    return t.casefold()


def _csv(directory, name, alt):
    p = os.path.join(directory, name)
    return p if os.path.exists(p) else os.path.join(directory, alt)


def read_renaper(directory):
    lab = collections.defaultdict(lambda: {"M": 0, "F": 0})
    with open(_csv(directory, "nombres_propios_frecuentes_anio_sexo_provincia_2012_2024.csv", "f2.csv"), encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            lab[fold(r["nombre"])][r["sexo"]] += int(r["cantidad"])
    tot = collections.Counter()
    with open(_csv(directory, "nombres_propios_provincia_anio_2012_2024.csv", "f1.csv"), encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            for tok in fold(r["nombre"]).split():
                tot[tok] += int(r["cantidad"])
    return lab, tot


def build(directory):
    lab, tot = read_renaper(directory)
    f, m, x = set(), set(), set(UNISEX)
    stats = {"renaper_sex": 0, "ending": 0, "reviewed": 0, "adult": 0}
    for n, c in lab.items():
        if c["M"] and c["F"]:
            lo, hi = sorted((c["M"], c["F"]))
            if hi < 20 * lo:  # not overwhelming: ambiguous
                x.add(n)
                continue
        (m if c["M"] > c["F"] else f).add(n)
        stats["renaper_sex"] += 1
    for n, v in tot.items():
        if n in PARTICLES or len(n) < 3 or not n.isalpha() or n in lab or n in x or v < MIN_BIRTHS:
            continue
        if n in MALE_EXC:
            m.add(n)
        elif n in FEMALE_EXC:
            f.add(n)
        elif n.endswith("a"):
            f.add(n)
        elif n.endswith("o"):
            m.add(n)
        else:
            continue
        stats["ending"] += 1
    for src, dest in ((MALE_OTHER, m), (FEMALE_OTHER, f)):
        for n in src:
            if n not in x:
                dest.add(n)
                stats["reviewed"] += 1
    for src, dest in ((ADULT_F, f), (ADULT_M, m)):
        for n in src:
            if n not in x:
                dest.add(fold(n))
                stats["adult"] += 1
    both = f & m
    # a name reviewed as one sex and labelled the other by RENAPER: RENAPER wins
    for n in both:
        if n in lab:
            (m if lab[n]["M"] > lab[n]["F"] else f).discard(n)
            (f if lab[n]["M"] > lab[n]["F"] else m).discard(n)
    both = f & m
    x |= both
    f -= x
    m -= x
    return sorted(f), sorted(m), sorted(x), stats


def render(f, m, x):
    data = {"f": " ".join(f), "m": " ".join(m), "x": " ".join(x)}
    js = json.dumps(data, ensure_ascii=True, separators=(",", ":"), sort_keys=True)
    mjs = MJS_HEAD + "var DATA = " + js + ";\n" + MJS_BODY
    return js + "\n", mjs


MJS_HEAD = """/* GENERATED by scripts/build_given_names.py (the data) - do not edit by hand.
   Source: RENAPER «Nombres propios en Argentina» (datos.gob.ar, CC-BY 4.0).
   The rule is the mirror of app/core/given_names.py (tests/given-names.test.mjs pins the parity):
   every word of the given names, never the surname; the first recognised UNAMBIGUOUS
   name decides; nothing recognised -> "" and the form asks as before. */
"""

MJS_BODY = """var PARTICLES = { de: 1, del: 1, la: 1, las: 1, los: 1, el: 1, y: 1, e: 1, san: 1, santa: 1, da: 1, "do": 1, di: 1 };
var TABLE = null;

function table() {
  if (TABLE) return TABLE;
  TABLE = Object.create(null);
  DATA.f.split(" ").forEach(function (n) { if (n) TABLE[n] = "F"; });
  DATA.m.split(" ").forEach(function (n) { if (n) TABLE[n] = "M"; });
  return TABLE;
}

function fold(text) {
  return String(text == null ? "" : text).toLowerCase().normalize("NFKD")
    .replace(/[\\u0300-\\u036f]/g, "").replace(/[^a-z0-9]+/g, " ").trim();
}

/** "F" | "M" | "" for a given-names string. */
export function sexFor(nombre) {
  var words = fold(nombre).split(" "), t = table();
  for (var i = 0; i < words.length; i++) {
    if (!words[i] || PARTICLES[words[i]] === 1) continue;
    if (t[words[i]]) return t[words[i]];
  }
  return "";
}

"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--renaper-dir", required=True)
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    f, m, x, stats = build(a.renaper_dir)
    js, mjs = render(f, m, x)
    if a.check:
        ok = open(OUT_JSON, encoding="utf-8").read() == js and open(OUT_MJS, encoding="utf-8").read() == mjs
        print("up to date" if ok else "STALE")
        return 0 if ok else 1
    open(OUT_JSON, "w", encoding="utf-8").write(js)
    open(OUT_MJS, "w", encoding="utf-8").write(mjs)
    print("female", len(f), "male", len(m), "unisex", len(x), stats, "bytes", len(js))
    return 0


if __name__ == "__main__":
    sys.exit(main())
