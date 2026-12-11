/* round29-home.mjs — what demo.humanrounds.org served for the example-town
   pack on 2026-12-02 (names and words per language) and the steps of
   templates/index.html renderResultados over it. Read by
   tests/usability-round29-search.test.mjs and
   tests/usability-round29-review-search.test.mjs. */
import { readFileSync } from "node:fs";
import * as S from "../../static/platform/search.mjs";
import * as L from "../../static/platform/listing.mjs";

const leer = (f) => JSON.parse(readFileSync(new URL("../../packs/example-town/" + f, import.meta.url), "utf8"));
export const PACK = leer("servicios.json").servicios;
const CENTROS_PACK = leer("centros-salud.json").centros || [];
// `animales`: the centre sees animals (Search.humanosAntes, round 37 J5)
export const CENTROS_ES = CENTROS_PACK.map((c) => ({ slug: c.slug, name: c.name, animales: !!c.animales }));
const ANIMALES = Object.fromEntries(CENTROS_PACK.map((c) => [c.slug, !!c.animales]));
const ENLACES_ES = leer("enlaces.json").enlaces || [];
const CENTRO_DE_ENLACE = Object.fromEntries(ENLACES_ES.map((e) => [e.id, e.centro || ""]));
export const PEDIATRICA = "guardia-pediatrica-hospital";
export const GUARDIA = "guardia-sampleton-hospital";

/* What the demo served, per language: serv[id] = [nombre, palabras,
   palabras_excluidas?, categoria?]; links [id, nombre, href, palabras];
   centros [slug, name]. */
export const SERVIDO = {
  de: {
    serv: {
      "medicina-general-riverside-clinic": ["Allgemeinmedizin",["Hausarzt","Allgemeinmedizin","Innere Medizin"],[],"especialidades"],
      "medicina-general-lakeview-clinic": ["Allgemeinmedizin",["Hausarzt","Allgemeinmedizin","Innere Medizin"],[],"especialidades"],
      "medicina-general-maternity": ["Allgemeinmedizin",["Hausarzt","Allgemeinmedizin","Innere Medizin"],[],"especialidades"],
      "demanda-espontanea-riverside-clinic": ["Akutsprechstunde ohne Termin",["Akutsprechstunde ohne Termin","Behandlung ohne Termin","leichte Notfallbehandlung","Bereitschaftskonsultation"],[],"especialidades"],
      "demanda-espontanea-lakeview-clinic": ["Akutsprechstunde ohne Termin",["Akutsprechstunde ohne Termin","Behandlung ohne Termin","leichte Notfallbehandlung","Bereitschaftskonsultation"],[],"especialidades"],
      "curaciones-riverside-clinic": ["Wundversorgung und Wundkontrolle",["Wundversorgung","Wunden","Wundkontrolle"],[],"especialidades"],
      "adulto-mayor-lakeview-clinic": ["Gesundheitscheck f\u00fcr Senioren",["Geriatrie","Senioren","Geriatrische Kontrolle","Drittes Lebensalter"],[],"especialidades"],
      "enfermeria-presion-riverside-clinic": ["Krankenpflege - Blutdruckkontrolle",["Blutdruck","Arterieller Blutdruck","Krankenpflege"],[],"especialidades"],
      "enfermeria-curaciones-lakeview-clinic": ["Pflegesprechstunde und Wundversorgung",["Krankenpflege","Wundversorgung","Injektionen"],[],"especialidades"],
      "pediatria-maternity": ["P\u00e4diatrie",["Kinderarzt","P\u00e4diatrie","Kinder","Vorsorgeuntersuchung f\u00fcr Kinder"],[],"especialidades"],
      "pediatria-riverside-clinic": ["P\u00e4diatrie",["Kinderarzt","P\u00e4diatrie","Kinder","Vorsorgeuntersuchung f\u00fcr Kinder"],[],"especialidades"],
      "pediatria-lakeview-clinic": ["P\u00e4diatrie",["Kinderarzt","P\u00e4diatrie","Kinder","Vorsorgeuntersuchung f\u00fcr Kinder"],[],"especialidades"],
      "nino-sano-maternity": ["Vorsorgeuntersuchung f\u00fcr Kinder",["Vorsorgeuntersuchung f\u00fcr Kinder","Gesundheitsheft","p\u00e4diatrische Kontrolle"],[],"especialidades"],
      "peso-talla-bebes-maternity": ["Gewichts- und Gr\u00f6\u00dfenkontrolle f\u00fcr Babys",["Gewichtskontrolle","Gr\u00f6\u00dfenkontrolle","Babys","S\u00e4uglingspflege"],[],"especialidades"],
      "guardia-pediatrica-hospital": ["Spontankonsultation in der p\u00e4diatrischen Notaufnahme",["P\u00e4diatrische Notaufnahme","P\u00e4diatrischer Notfall","Fieber","Kind mit Fieber","Fieber bei Kindern","Baby mit Fieber","geschlagenes Kind","Schmerzen nach einem Schlag","ist hingefallen","hat sich gesto\u00dfen","Schlag","geschwollenes Handgelenk","geschwollener Kn\u00f6chel","hebt den Arm nicht","den Arm heben","hat sich verletzt","Verbrennung","verbrannte sich","verbrannt","kochendes Wasser","Blasen"],[],"especialidades"],
      "cardiologia-sampleton-hospital": ["Kardiologie",["Kardiologie","Herz","Elektrokardiogramm","Bluthochdruck"],[],"especialidades"],
      "electrocardiograma-hospital": ["Elektrokardiogramm",["Elektrokardiogramm","EKG"],[],"estudios"],
      "ergometria-hospital": ["Ergometrie",["Ergometrie","Belastungstest"],[],"estudios"],
      "marcapasos-hospital": ["Herzschrittmacher-Kontrolle",["Herzschrittmacher","Herzschrittmacher-Kontrolle"],[],"especialidades"],
      "ecocardiograma-anexo": ["Echokardiogramm",["Echokardiogramm","Herz-Echo-Doppler"],[],"estudios"],
      "nutricion-riverside-clinic": ["Ern\u00e4hrung",["Ern\u00e4hrung","Ern\u00e4hrungsberater","Di\u00e4t","Gewichtskontrolle"],[],"especialidades"],
      "nutricion-lakeview-clinic": ["Ern\u00e4hrung",["Ern\u00e4hrung","Ern\u00e4hrungsberater","Di\u00e4t","Gewichtskontrolle"],[],"especialidades"],
      "nutricion-infantil-maternity": ["Kinderern\u00e4hrung",["Kinderern\u00e4hrung","Kinderern\u00e4hrungsberater"],[],"especialidades"],
      "endocrinologia-hospital": ["Endokrinologie",["Endokrinologie","Diabetes","Schilddr\u00fcse"],[],"especialidades"],
      "diabetes-lakeview-clinic": ["Diabetes-Kontrolle (Kapillarblutzucker)",["Blutzucker","Diabetes","Zucker-Kontrolle"],[],"especialidades"],
      "podologia-lakeview-clinic": ["Podologie f\u00fcr diabetischen Fu\u00df",["Podologie","diabetischer Fu\u00df"],[],"especialidades"],
      "ginecologia-obstetricia-maternity": ["Gyn\u00e4kologie und Geburtshilfe",["Gyn\u00e4kologie","Geburtshilfe","Schwangerschaft","schwanger","ich bin schwanger"],[],"especialidades"],
      "control-prenatal-maternity": ["Schwangerschaftsvorsorge",["Schwangerschaftsvorsorge","Schwangerschaft","Geburtshilfe","schwanger","ich bin schwanger","ich bin schwanger geworden"],[],"especialidades"],
      "pap-maternity": ["Papanicolaou-Abstrich (PAP)",["Papanicolaou","PAP","Kolposkopie"],[],"estudios"],
      "planificacion-familiar-riverside-clinic": ["Familienplanung und Empf\u00e4ngnisverh\u00fctung",["Familienplanung","Empf\u00e4ngnisverh\u00fctung","Verh\u00fctungsmethoden"],[],"especialidades"],
      "ginecologia-riverside-clinic": ["Gyn\u00e4kologie",["Gyn\u00e4kologie","gyn\u00e4kologische Vorsorgeuntersuchung"],[],"especialidades"],
      "traumatologia-hospital": ["Traumatologie",["Traumatologie","Fraktur","Verstauchung","Traumatologe","Knochen","Schulterschmerzen","Handgelenksschmerzen","Knieschmerzen","Kn\u00f6chelschmerzen","R\u00fcckenschmerzen","Knie","Armschmerzen","Schmerzen beim Anheben des Arms","Sportverletzung","Schlag","ich habe mich gesto\u00dfen","hat sich gesto\u00dfen","geschwollenes Handgelenk","geschwollener Kn\u00f6chel","Schwellung","Ellbogen","Ellbogenschmerzen","Kn\u00f6chel","ich habe mich verdreht/umgeknickt","Verstauchung","kann den Arm nicht heben","hebt den Arm nicht"],[],"especialidades"],
      "yeso-fracturas-hospital": ["Gips und Frakturkontrolle",["Gips","Frakturkontrolle","Fraktur","gebrochener Knochen"],[],"especialidades"],
      "kinesiologia-lakeview-clinic": ["Kinesiologie und Rehabilitation",["Kinesiologie","Rehabilitation","Physiotherapie"],[],"especialidades"],
      "kinesiologia-respiratoria-maternity": ["P\u00e4diatrische respiratorische Kinesiologie",["Respiratorische Kinesiologie","Bronchiolitis","P\u00e4diatrische Kinesiologie"],[],"especialidades"],
      "odontologia-riverside-clinic": ["Allgemeine Zahnheilkunde",["Zahnheilkunde","Zahnarzt","Karies","Zahnreinigung"],[],"especialidades"],
      "odontologia-lakeview-clinic": ["Allgemeine Zahnheilkunde",["Zahnheilkunde","Zahnarzt","Karies","Zahnreinigung"],[],"especialidades"],
      "odontopediatria-maternity": ["Kinderzahnheilkunde",["Kinderzahnheilkunde","Kinderzahnarzt"],[],"especialidades"],
      "urgencias-odontologicas-riverside-clinic": ["Zahn\u00e4rztliche Notf\u00e4lle",["Zahn\u00e4rztlicher Notfall","Zahnschmerzen"],[],"especialidades"],
      "urgencias-odontologicas-lakeview-clinic": ["Zahn\u00e4rztliche Notf\u00e4lle",["Zahn\u00e4rztlicher Notfall","Zahnschmerzen"],[],"especialidades"],
      "otorrinolaringologia-hospital": ["Otorhinolaryngologie",["Otorhinolaryngologie","Ohr","Hals"],[],"especialidades"],
      "fonoaudiologia-maternity": ["Phoniaterie und Logop\u00e4die",["Phoniatrie und Logop\u00e4die","Sprache","Geh\u00f6r","spricht","Stimme","Heiserkeit","Dysphonie","Aphonie","aphonisch (weiblich)","aphonisch (m\u00e4nnlich)"],[],"especialidades"],
      "fonoaudiologia-infantil-riverside-clinic": ["Kinderlogop\u00e4die (Sprache)",["Kinderlogop\u00e4die","Sprachst\u00f6rung","spricht","spricht nicht","spricht aus","stottert","Stottern"],[],"especialidades"],
      "audiometria-anexo": ["Audiometrie",["Audiometrie","H\u00f6rpr\u00fcfung"],[],"estudios"],
      "otoemisiones-maternity": ["Otoakustische Emissionen (Neugeborenenscreening)",["Otoakustische Emissionen","Neugeborenen-H\u00f6rscreening","OAE","Geh\u00f6r","Geh\u00f6r des Babys","Ohr des Babys","Neugeborenes","Baby","H\u00f6rtest","h\u00f6rt","h\u00f6rt zu"],[],"estudios"],
      "psicologia-riverside-clinic": ["Psychologie f\u00fcr Erwachsene",["Psychologie","Psychologe","psychische Gesundheit"],[],"especialidades"],
      "psicologia-lakeview-clinic": ["Psychologie f\u00fcr Erwachsene",["Psychologie","Psychologe","psychische Gesundheit"],[],"especialidades"],
      "psicologia-infantil-maternity": ["Kinderpsychologie",["Kinderpsychologie","Psychop\u00e4dagogik"],[],"especialidades"],
      "psiquiatria-hospital": ["Psychiatrie",["Psychiatrie","Psychiater"],[],"especialidades"],
      "grupo-adicciones-lakeview-clinic": ["Selbsthilfegruppe f\u00fcr Suchterkrankungen",["Suchterkrankungen","Selbsthilfegruppe","problematischer Konsum"],[],"especialidades"],
      "laboratorio-anexo": ["Labor",["Blutuntersuchung","Labor","klinische Analysen"],[],"estudios"],
      "radiografia-anexo": ["R\u00f6ntgen",["R\u00f6ntgenaufnahme","R\u00f6ntgenbild","R\u00f6ntgenstrahlen","R\u00f6ntgen"],[],"estudios"],
      "ecografia-general-anexo": ["Allgemeine Sonographie",["Sono","Sonographie","Ultraschall"],[],"estudios"],
      "ecografia-abdominal-anexo": ["Abdomensonographie",["Abdomensonographie","Bauchultraschall"],[],"estudios"],
      "ecografia-obstetrica-maternity": ["Geburtshilflicher Ultraschall",["geburtshilflicher Ultraschall","Schwangerschaftsultraschall"],[],"estudios"],
      "mamografia-anexo": ["Mammographie",["Mammographie","Brustuntersuchung"],[],"estudios"],
      "tomografia-anexo": ["Computertomographie",["Tomographie","CT","Computertomographie"],[],"estudios"],
      "entrega-resultados-anexo": ["Ausgabe von Laborergebnissen",["Ergebnisse","Ergebnisse abholen","Laborergebnisse"],[],"estudios"],
      "taller-gimnasia-lakeview-clinic": ["Gymnastik-Workshop f\u00fcr Senioren",["Gymnastik-Workshop","Senioren","k\u00f6rperliche Aktivit\u00e4t"],[],"consultorios"],
      "taller-estimulacion-maternity": ["Workshop f\u00fcr Fr\u00fchf\u00f6rderung",["Fr\u00fchf\u00f6rderung","Baby-Workshop"],[],"consultorios"],
      "grupo-ansiedad-riverside-clinic": ["Angstgruppe",["Angst","Therapiegruppe","Beklemmung"],[],"consultorios"],
      "taller-memoria-lakeview-clinic": ["Workshop f\u00fcr kognitives Training",["Ged\u00e4chtnis","kognitives Training","Senioren","das Ged\u00e4chtnis trainieren","Ged\u00e4chtnisgruppe","Menschen in meinem Alter","Vergesslichkeit"],[],"consultorios"],
      "cesacion-tabaquica-hospital": ["Raucherentw\u00f6hnung",["mit dem Rauchen aufh\u00f6ren","Tabak","Raucherentw\u00f6hnung"],[],"consultorios"],
      "curso-embarazo-maternity": ["Kurs zur Schwangerschaftsbegleitung",["Schwangerschaftskurs","Geburtsvorbereitung","Schwangerschaftsbegleitung","Geburt","Vorbereitung auf die Geburt","Vorbereitung auf die Geburt","Geburtsvorbereitungskurs","Geburtsvorbereitungskurse"],[],"consultorios"],
      "espacio-adolescentes-riverside-clinic": ["Bereich f\u00fcr Jugendliche",["Jugendliche","Jugendbereich","Jugendgesundheit"],[],"consultorios"],
      "taller-escritura-lakeview-clinic": ["Schreibwerkstatt",["Schreibwerkstatt","Schreiben","Literaturwerkstatt"],[],"consultorios"],
      "vacunacion-riverside-clinic": ["Impfung",["Impfstoff","Impfstelle","Impfung","Impfkalender","Tetanus-Impfstoff","Tetanus","Doppelte Erwachsene","Dreifach-Impfstoff MMR","Hepatitis B","Grippeimpfstoff","Grippeimpfung","Impfpass","Impfpass","Impfausweis","Impfausweis","Impfkalender"],[],"consultorios"],
      "vacunacion-lakeview-clinic": ["Impfung",["Impfstoff","Impfstelle","Impfung","Tetanus-Impfstoff","Tetanus","Doppelte Erwachsene","Dreifach-Impfstoff MMR","Hepatitis B","Grippeimpfstoff","Grippeimpfung","Impfpass","Impfpass","Impfausweis","Impfausweis","Impfkalender"],[],"consultorios"],
      "vacunacion-maternity": ["Impfung",["Impfung","Impfstelle","Impfung f\u00fcr Babys","Tetanus-Impfstoff","Tetanus","Doppelte Erwachsene","Dreifach-Impfstoff MMR","Hepatitis B","Grippeimpfstoff","Grippeimpfung","Impfpass","Impfpass","Impfausweis","Impfausweis","Impfkalender"],[],"consultorios"],
      "vacunacion-antigripal-hospital": ["Grippeschutzimpfung-Kampagne",["Grippeschutzimpfung","Impfkampagne","Grippe"],[],"consultorios"],
      "calendario-vacunacion-riverside-clinic": ["Kontrolle des Impfkalenders",["Impfkalender","Gesundheitsheft"],[],"consultorios"],
      "dermatologia-hospital": ["Dermatologie",["Dermatologie","Haut","Muttermale"],[],"especialidades"],
      "oftalmologia-hospital": ["Ophthalmologie",["Ophthalmologie","Augen","Sehkraft"],[],"especialidades"],
      "agudeza-visual-escolar-hospital": ["Kontrolle der Sehsch\u00e4rfe f\u00fcr Schulkinder",["Sehsch\u00e4rfe","Sehtest f\u00fcr Schulkinder"],[],"especialidades"],
      "retinografia-anexo": ["Retinografie f\u00fcr Diabetiker",["Retinografie","Augenhintergrunduntersuchung f\u00fcr Diabetiker"],[],"estudios"],
      "urologia-hospital": ["Urologie",["Urologie","Prostata"],[],"especialidades"],
      "guardia-sampleton-hospital": ["Notaufnahme",["Notaufnahme","Notaufnahme des Krankenhauses","Notf\u00e4lle","Notf\u00e4lle","Unfall","Brustschmerzen","Atemnot","Fieber","hohes Fieber","Bauchschmerzen","Magenschmerzen","Abdominalschmerzen","Notfall","Notfall","Schnitt","ich habe mich geschnitten","tiefer Schnitt","blutende Wunde","Blutung","es h\u00f6rt nicht auf zu bluten","es blutet stark","H\u00e4morrhagie","Verbrennung","ich habe mich verbrannt","verbrannte sich","verbrannt","kochendes Wasser","Blasen"],[],"consultorios"],
      "ecografia-mamaria-maternity": ["Mammasonografie",["Mammasonografie","Brustsonografie"],[],"estudios"],
      "monitoreo-fetal-maternity": ["Fetale \u00dcberwachung",["fetale \u00dcberwachung","\u00dcberwachung des Babys"],[],"estudios"],
      "castracion-perro-zoonosis": ["Kastration von Hunden",["Kastration","Hund","Sterilisation"],[],"especialidades"],
      "castracion-gato-zoonosis": ["Kastration von Katzen",["Kastration","Katze","Sterilisation"],[],"especialidades"],
      "antirrabica-zoonosis": ["Tollwutimpfung",["Tollwut-","Tollwut","Impfung"],[],"especialidades"]
    },
    links: [
      ["telemedicina","Telemedizin","/telemedicine",["Telemedizin","Videosprechstunde","Virtuelle Sprechstunde","Online-Arzt","Videoanruf","Video-Anruf","Videosprechstunde","Online-Sprechstunde","Sprechstunde per Videoanruf","Versorgung von zu Hause aus","Fernkonsultation","Fieber","Husten","Schnupfen","Erk\u00e4ltung","Erk\u00e4ltung","Grippe","Angina","Halsschmerzen","Hautausschlag","Pickel","Hautreaktion","Stich","Rezept","Kopfschmerzen"]],
      ["zoonosis","Zoonosen","/zoonosis",["Zoonosen","Tollwut-","Tollwut-","Tollwutimpfung","Kastration","Sterilisation","Mikrochip","chippen","verantwortungsvolle Haustierhaltung","Haustier","Hund","Katze"]],
      ["donar-sangre","Blut spenden","/blood-donation",["Blut spenden","Blutspende","Spender","H\u00e4motherapie","Blutbank"]],
      ["subir-orden","\u00dcberweisung hochladen","/upload-order",["subir orden","cargar orden","subir la orden","cargar la orden","orden m\u00e9dica","orden medica","pedido m\u00e9dico","pedido medico","orden de derivaci\u00f3n","orden de derivacion","derivaci\u00f3n","derivacion","pedido de estudio","foto de la orden","upload order","upload referral","referral","medical order"]]
    ],
    centros: [["sampleton-hospital","Sampleton Hospital"],["riverside-clinic","Klinik Riverside"],["lakeview-clinic","Klinik Lakeview"],["maternity-center","Geburtshilfezentrum"],["diagnostic-center","Diagnostikzentrum"],["sampleton-zoonosis","Zoonose Sampleton"]]
  },
  fr: {
    serv: {
      "medicina-general-riverside-clinic": ["M\u00e9decine g\u00e9n\u00e9rale",["m\u00e9decin clinicien","m\u00e9decine g\u00e9n\u00e9rale","clinique m\u00e9dicale"],[],"especialidades"],
      "medicina-general-lakeview-clinic": ["M\u00e9decine g\u00e9n\u00e9rale",["m\u00e9decin clinicien","m\u00e9decine g\u00e9n\u00e9rale","clinique m\u00e9dicale"],[],"especialidades"],
      "medicina-general-maternity": ["M\u00e9decine g\u00e9n\u00e9rale",["m\u00e9decin clinicien","m\u00e9decine g\u00e9n\u00e9rale","clinique m\u00e9dicale"],[],"especialidades"],
      "demanda-espontanea-riverside-clinic": ["Consultation sans rendez-vous",["consultation sans rendez-vous","prise en charge sans rendez-vous","urgence mineure","consultation des urgences"],[],"especialidades"],
      "demanda-espontanea-lakeview-clinic": ["Consultation sans rendez-vous",["consultation sans rendez-vous","prise en charge sans rendez-vous","urgence mineure","consultation des urgences"],[],"especialidades"],
      "curaciones-riverside-clinic": ["Soins et contr\u00f4le des plaies",["soins infirmiers","plaies","contr\u00f4le de plaie"],[],"especialidades"],
      "adulto-mayor-lakeview-clinic": ["Bilan de sant\u00e9 de la personne \u00e2g\u00e9e",["g\u00e9riatrie","personne \u00e2g\u00e9e","contr\u00f4le g\u00e9riatrique","troisi\u00e8me \u00e2ge"],[],"especialidades"],
      "enfermeria-presion-riverside-clinic": ["Soins infirmiers - contr\u00f4le de la tension art\u00e9rielle",["pression","tension art\u00e9rielle","soins infirmiers"],[],"especialidades"],
      "enfermeria-curaciones-lakeview-clinic": ["Consultation infirmi\u00e8re et pansements",["soins infirmiers","pansements","injections"],[],"especialidades"],
      "pediatria-maternity": ["P\u00e9diatrie",["p\u00e9diatre","p\u00e9diatrie","enfants","contr\u00f4le de l'enfant sain"],[],"especialidades"],
      "pediatria-riverside-clinic": ["P\u00e9diatrie",["p\u00e9diatre","p\u00e9diatrie","enfants","contr\u00f4le de l'enfant sain"],[],"especialidades"],
      "pediatria-lakeview-clinic": ["P\u00e9diatrie",["p\u00e9diatre","p\u00e9diatrie","enfants","contr\u00f4le de l'enfant sain"],[],"especialidades"],
      "nino-sano-maternity": ["Contr\u00f4le de l'enfant sain",["contr\u00f4le de l'enfant sain","carnet de sant\u00e9","contr\u00f4le p\u00e9diatrique"],[],"especialidades"],
      "peso-talla-bebes-maternity": ["Contr\u00f4le du poids et de la taille des b\u00e9b\u00e9s",["contr\u00f4le du poids","contr\u00f4le de la taille","b\u00e9b\u00e9s","pu\u00e9riculture"],[],"especialidades"],
      "guardia-pediatrica-hospital": ["Consultation spontan\u00e9e aux urgences p\u00e9diatriques",["urgences p\u00e9diatriques","urgence p\u00e9diatrique","fi\u00e8vre","enfant f\u00e9brile","fi\u00e8vre chez l'enfant","b\u00e9b\u00e9 f\u00e9brile","enfant frapp\u00e9","douleur apr\u00e8s un choc","il/elle est tomb\u00e9(e)","il/elle s'est frapp\u00e9(e)","choc","poignet enfl\u00e9","cheville enfl\u00e9e","ne l\u00e8ve pas le bras","lever le bras","il/elle s'est bless\u00e9(e)","br\u00fblure","s'est br\u00fbl\u00e9","br\u00fbl\u00e9","eau bouillante","ampoules"],[],"especialidades"],
      "cardiologia-sampleton-hospital": ["Cardiologie",["cardiologie","c\u0153ur","\u00e9lectrocardiogramme","hypertension"],[],"especialidades"],
      "electrocardiograma-hospital": ["\u00c9lectrocardiogramme",["\u00e9lectrocardiogramme","ECG"],[],"estudios"],
      "ergometria-hospital": ["Ergom\u00e9trie",["ergom\u00e9trie","\u00e9preuve d'effort"],[],"estudios"],
      "marcapasos-hospital": ["Contr\u00f4le de stimulateur cardiaque",["stimulateur cardiaque","contr\u00f4le de stimulateur cardiaque"],[],"especialidades"],
      "ecocardiograma-anexo": ["\u00c9chocardiogramme",["\u00e9chocardiogramme","\u00e9cho doppler cardiaque"],[],"estudios"],
      "nutricion-riverside-clinic": ["Nutrition",["nutrition","nutritionniste","r\u00e9gime","contr\u00f4le du poids"],[],"especialidades"],
      "nutricion-lakeview-clinic": ["Nutrition",["nutrition","nutritionniste","r\u00e9gime","contr\u00f4le du poids"],[],"especialidades"],
      "nutricion-infantil-maternity": ["Nutrition infantile",["nutrition infantile","nutritionniste pour enfants"],[],"especialidades"],
      "endocrinologia-hospital": ["Endocrinologie",["endocrinologie","diab\u00e8te","thyro\u00efde"],[],"especialidades"],
      "diabetes-lakeview-clinic": ["Contr\u00f4le du diab\u00e8te (glyc\u00e9mie capillaire)",["glyc\u00e9mie","diab\u00e8te","contr\u00f4le du sucre"],[],"especialidades"],
      "podologia-lakeview-clinic": ["Podologie pour pied diab\u00e9tique",["podologie","pied diab\u00e9tique"],[],"especialidades"],
      "ginecologia-obstetricia-maternity": ["Gyn\u00e9cologie et Obst\u00e9trique",["gyn\u00e9cologie","obst\u00e9trique","grossesse","enceinte","je suis enceinte"],[],"especialidades"],
      "control-prenatal-maternity": ["Suivi pr\u00e9natal",["suivi pr\u00e9natal","grossesse","obst\u00e9trique","enceinte","je suis enceinte","je suis tomb\u00e9e enceinte"],[],"especialidades"],
      "pap-maternity": ["Papanicolaou (Frottis)",["frottis (test de Papanicolaou)","frottis","colposcopie"],[],"estudios"],
      "planificacion-familiar-riverside-clinic": ["Planification familiale et contraception",["planification familiale","contraception","m\u00e9thodes contraceptives"],[],"especialidades"],
      "ginecologia-riverside-clinic": ["Gyn\u00e9cologie",["gyn\u00e9cologie","examen gyn\u00e9cologique"],[],"especialidades"],
      "traumatologia-hospital": ["Traumatologie",["traumatologie","fracture","entorse","traumatologue","os","douleur \u00e0 l'\u00e9paule","douleur au poignet","douleur au genou","douleur \u00e0 la cheville","douleur au dos","genou","douleur au bras","douleur en levant le bras","blessure sportive","choc","je me suis frapp\u00e9(e)","il/elle s'est frapp\u00e9(e)","poignet enfl\u00e9","cheville enfl\u00e9e","enflure","coude","douleur au coude","cheville","je me suis tordu","entorse","il/elle ne peut pas lever le bras","ne l\u00e8ve pas le bras"],[],"especialidades"],
      "yeso-fracturas-hospital": ["Pl\u00e2tre et contr\u00f4le de fractures",["pl\u00e2tre","contr\u00f4le de fracture","fracture","os cass\u00e9"],[],"especialidades"],
      "kinesiologia-lakeview-clinic": ["Kin\u00e9sith\u00e9rapie et r\u00e9\u00e9ducation",["kin\u00e9sith\u00e9rapie","r\u00e9\u00e9ducation","physioth\u00e9rapie"],[],"especialidades"],
      "kinesiologia-respiratoria-maternity": ["Kin\u00e9sith\u00e9rapie respiratoire p\u00e9diatrique",["kin\u00e9sith\u00e9rapie respiratoire","bronchiolite","kin\u00e9sith\u00e9rapie p\u00e9diatrique"],[],"especialidades"],
      "odontologia-riverside-clinic": ["Odontologie g\u00e9n\u00e9rale",["odontologie","dentiste","carie","d\u00e9tartrage dentaire"],[],"especialidades"],
      "odontologia-lakeview-clinic": ["Odontologie g\u00e9n\u00e9rale",["odontologie","dentiste","carie","d\u00e9tartrage dentaire"],[],"especialidades"],
      "odontopediatria-maternity": ["Odontop\u00e9diatrie",["odontop\u00e9diatrie","dentiste pour enfants"],[],"especialidades"],
      "urgencias-odontologicas-riverside-clinic": ["Urgences odontologiques",["urgence odontologique","mal de dent"],[],"especialidades"],
      "urgencias-odontologicas-lakeview-clinic": ["Urgences odontologiques",["urgence odontologique","mal de dent"],[],"especialidades"],
      "otorrinolaringologia-hospital": ["Otorhinolaryngologie",["otorhinolaryngologie","oreille","gorge"],[],"especialidades"],
      "fonoaudiologia-maternity": ["Orthophonie",["orthophonie","langage","audition","parle","voix","raucit\u00e9","dysphonie","aphonie","aphonique (f\u00e9minin)","aphonique (masculin)"],[],"especialidades"],
      "fonoaudiologia-infantil-riverside-clinic": ["Orthophonie infantile (langage)",["orthophonie infantile","trouble du langage","parle","ne parle pas","prononce","b\u00e9gaie","b\u00e9gaiement"],[],"especialidades"],
      "audiometria-anexo": ["Audiom\u00e9trie",["audiom\u00e9trie","\u00e9valuation auditive"],[],"estudios"],
      "otoemisiones-maternity": ["Oto-\u00e9missions acoustiques (d\u00e9pistage n\u00e9onatal)",["oto-\u00e9missions","d\u00e9pistage auditif n\u00e9onatal","OEA","audition","audition du b\u00e9b\u00e9","oreille du b\u00e9b\u00e9","nouveau-n\u00e9","b\u00e9b\u00e9","test auditif","entend","\u00e9coute"],[],"estudios"],
      "psicologia-riverside-clinic": ["Psychologie adultes",["psychologie","psychologue","sant\u00e9 mentale"],[],"especialidades"],
      "psicologia-lakeview-clinic": ["Psychologie adultes",["psychologie","psychologue","sant\u00e9 mentale"],[],"especialidades"],
      "psicologia-infantil-maternity": ["Psychologie infantile",["psychologie infantile","psychop\u00e9dagogie"],[],"especialidades"],
      "psiquiatria-hospital": ["Psychiatrie",["psychiatrie","psychiatre"],[],"especialidades"],
      "grupo-adicciones-lakeview-clinic": ["Groupe de soutien pour les addictions",["addictions","groupe de soutien","consommation probl\u00e9matique"],[],"especialidades"],
      "laboratorio-anexo": ["Laboratoire",["analyse de sang","laboratoire","analyses cliniques"],[],"estudios"],
      "radiografia-anexo": ["Radiographie",["radiographie","plaque","rayons x","radiographie"],[],"estudios"],
      "ecografia-general-anexo": ["\u00c9chographie g\u00e9n\u00e9rale",["\u00e9cho","\u00e9chographie","ultrason"],[],"estudios"],
      "ecografia-abdominal-anexo": ["\u00c9chographie abdominale",["\u00e9chographie abdominale","\u00e9cho de l'abdomen"],[],"estudios"],
      "ecografia-obstetrica-maternity": ["\u00c9chographie obst\u00e9tricale",["\u00e9chographie obst\u00e9tricale","\u00e9cho de grossesse"],[],"estudios"],
      "mamografia-anexo": ["Mammographie",["mammographie","contr\u00f4le mammaire"],[],"estudios"],
      "tomografia-anexo": ["Tomodensitom\u00e9trie",["tomographie","scanner","tomodensitom\u00e9trie"],[],"estudios"],
      "entrega-resultados-anexo": ["Remise des r\u00e9sultats de laboratoire",["r\u00e9sultats","retirer les r\u00e9sultats","r\u00e9sultats de laboratoire"],[],"estudios"],
      "taller-gimnasia-lakeview-clinic": ["Atelier de gymnastique pour seniors",["atelier de gymnastique","seniors","activit\u00e9 physique"],[],"consultorios"],
      "taller-estimulacion-maternity": ["Atelier d'\u00e9veil pr\u00e9coce",["\u00e9veil pr\u00e9coce","atelier pour b\u00e9b\u00e9s"],[],"consultorios"],
      "grupo-ansiedad-riverside-clinic": ["Groupe d'anxi\u00e9t\u00e9",["anxi\u00e9t\u00e9","groupe th\u00e9rapeutique","angoisse"],[],"consultorios"],
      "taller-memoria-lakeview-clinic": ["Atelier de stimulation cognitive",["m\u00e9moire","stimulation cognitive","seniors","exerciser la m\u00e9moire","groupe de m\u00e9moire","des gens de mon \u00e2ge","oublis"],[],"consultorios"],
      "cesacion-tabaquica-hospital": ["Sevrage tabagique",["arr\u00eater de fumer","tabac","sevrage tabagique"],[],"consultorios"],
      "curso-embarazo-maternity": ["Cours d'accompagnement de la grossesse",["cours de grossesse","pr\u00e9paration \u00e0 l'accouchement","accompagnement de la grossesse","accouchement","pr\u00e9paration \u00e0 l'accouchement","se pr\u00e9parer \u00e0 l'accouchement","cours d'accouchement","s\u00e9ances de pr\u00e9paration \u00e0 l'accouchement"],[],"consultorios"],
      "espacio-adolescentes-riverside-clinic": ["Espace pour adolescents",["adolescents","espace jeunes","sant\u00e9 des adolescents"],[],"consultorios"],
      "taller-escritura-lakeview-clinic": ["Atelier d'\u00e9criture",["atelier d'\u00e9criture","\u00e9criture","atelier litt\u00e9raire"],[],"consultorios"],
      "vacunacion-riverside-clinic": ["Vaccination",["vaccin","centre de vaccination","vaccination","calendrier de vaccination","antit\u00e9tanique","t\u00e9tanos","double adultes","triple virale","h\u00e9patite b","antigrippale","vaccin contre la grippe","carnet de vaccins","carnet de vaccination","carnet de vaccins","carnet de vaccination","calendrier des vaccins"],[],"consultorios"],
      "vacunacion-lakeview-clinic": ["Vaccination",["vaccin","centre de vaccination","vaccination","antit\u00e9tanique","t\u00e9tanos","double adultes","triple virale","h\u00e9patite b","antigrippale","vaccin contre la grippe","carnet de vaccins","carnet de vaccination","carnet de vaccins","carnet de vaccination","calendrier des vaccins"],[],"consultorios"],
      "vacunacion-maternity": ["Vaccination",["vaccin","centre de vaccination","vaccination des b\u00e9b\u00e9s","antit\u00e9tanique","t\u00e9tanos","double adultes","triple virale","h\u00e9patite b","antigrippale","vaccin contre la grippe","carnet de vaccins","carnet de vaccination","carnet de vaccins","carnet de vaccination","calendrier des vaccins"],[],"consultorios"],
      "vacunacion-antigripal-hospital": ["Vaccination campagne grippe",["vaccin antigrippal","campagne de vaccination","grippe"],[],"consultorios"],
      "calendario-vacunacion-riverside-clinic": ["Contr\u00f4le du calendrier de vaccination",["calendrier de vaccination","carnet de sant\u00e9"],[],"consultorios"],
      "dermatologia-hospital": ["Dermatologie",["dermatologie","peau","grains de beaut\u00e9"],[],"especialidades"],
      "oftalmologia-hospital": ["Ophtalmologie",["ophtalmologie","yeux","vue"],[],"especialidades"],
      "agudeza-visual-escolar-hospital": ["Contr\u00f4le de l'acuit\u00e9 visuelle scolaire",["acuit\u00e9 visuelle","contr\u00f4le visuel scolaire"],[],"especialidades"],
      "retinografia-anexo": ["R\u00e9tinographie pour diab\u00e9tiques",["r\u00e9tinographie","fond d'\u0153il diab\u00e9tique"],[],"estudios"],
      "urologia-hospital": ["Urologie",["urologie","prostate"],[],"especialidades"],
      "guardia-sampleton-hospital": ["Urgences",["urgences","urgences de l'h\u00f4pital","urgences","urgences","accident","douleur thoracique","essoufflement","fi\u00e8vre","forte fi\u00e8vre","mal au ventre","mal \u00e0 l'estomac","douleur abdominale","urgence","urgence vitale","coupure","je me suis coup\u00e9","coupure profonde","plaie qui saigne","saignement","\u00e7a ne s'arr\u00eate pas de saigner","\u00e7a saigne beaucoup","h\u00e9morragie","br\u00fblure","je me suis br\u00fbl\u00e9","s'est br\u00fbl\u00e9","br\u00fbl\u00e9","eau bouillante","ampoules"],[],"consultorios"],
      "ecografia-mamaria-maternity": ["\u00c9chographie mammaire",["\u00e9chographie mammaire","\u00e9cho des seins"],[],"estudios"],
      "monitoreo-fetal-maternity": ["Monitoring f\u0153tal",["monitoring f\u0153tal","monitoring du b\u00e9b\u00e9"],[],"estudios"],
      "castracion-perro-zoonosis": ["Castration de chien",["castration","chien","st\u00e9rilisation"],[],"especialidades"],
      "castracion-gato-zoonosis": ["Castration de chat",["castration","chat","st\u00e9rilisation"],[],"especialidades"],
      "antirrabica-zoonosis": ["Vaccin antirabique",["antirabique","rage","vaccin"],[],"especialidades"]
    },
    links: [
      ["telemedicina","T\u00e9l\u00e9m\u00e9decine","/telemedicine",["t\u00e9l\u00e9m\u00e9decine","consultation vid\u00e9o","consultation virtuelle","m\u00e9decin en ligne","appel vid\u00e9o","appel vid\u00e9o","t\u00e9l\u00e9consultation","consultation en ligne","consultation par appel vid\u00e9o","prise en charge \u00e0 domicile","consultation \u00e0 distance","fi\u00e8vre","toux","nez qui coule","rhume","rhume","grippe","angine","mal de gorge","\u00e9ruption cutan\u00e9e","boutons","r\u00e9action cutan\u00e9e","piq\u00fbre","ordonnance","mal de t\u00eate"]],
      ["zoonosis","Zoonoses","/zoonosis",["zoonoses","antirabique","antirabique","vaccin antirabique","castration","st\u00e9rilisation","puce","pucer","possession responsable d'animaux","animal de compagnie","chien","chat"]],
      ["donar-sangre","Donner du sang","/blood-donation",["donner du sang","don de sang","donneur","h\u00e9moth\u00e9rapie","banque du sang"]],
      ["subir-orden","T\u00e9l\u00e9charge ton ordonnance","/upload-order",["subir orden","cargar orden","subir la orden","cargar la orden","orden m\u00e9dica","orden medica","pedido m\u00e9dico","pedido medico","orden de derivaci\u00f3n","orden de derivacion","derivaci\u00f3n","derivacion","pedido de estudio","foto de la orden","upload order","upload referral","referral","medical order"]]
    ],
    centros: [["sampleton-hospital","H\u00f4pital de Sampleton"],["riverside-clinic","Clinique Riverside"],["lakeview-clinic","Clinique Lakeview"],["maternity-center","Centre de Maternit\u00e9"],["diagnostic-center","Centre de Diagnostic"],["sampleton-zoonosis","Zoonoses Sampleton"]]
  },
  it: {
    serv: {
      "medicina-general-riverside-clinic": ["Medicina generale",["medico clinico","medicina generale","clinica medica"],[],"especialidades"],
      "medicina-general-lakeview-clinic": ["Medicina generale",["medico clinico","medicina generale","clinica medica"],[],"especialidades"],
      "medicina-general-maternity": ["Medicina generale",["medico clinico","medicina generale","clinica medica"],[],"especialidades"],
      "demanda-espontanea-riverside-clinic": ["Accesso diretto",["accesso diretto","assistenza senza turno","urgenza lieve","visita di guardia"],[],"especialidades"],
      "demanda-espontanea-lakeview-clinic": ["Accesso diretto",["accesso diretto","assistenza senza turno","urgenza lieve","visita di guardia"],[],"especialidades"],
      "curaciones-riverside-clinic": ["Medicazioni e controllo ferite",["medicazioni","ferite","controllo ferite"],[],"especialidades"],
      "adulto-mayor-lakeview-clinic": ["Controllo della salute dell'anziano",["geriatria","anziano","controllo geriatrico","terza et\u00e0"],[],"especialidades"],
      "enfermeria-presion-riverside-clinic": ["Infermeria - controllo della pressione arteriosa",["pressione","pressione arteriosa","infermeria"],[],"especialidades"],
      "enfermeria-curaciones-lakeview-clinic": ["Consulto infermieristico e medicazioni",["infermeria","medicazioni","iniezioni"],[],"especialidades"],
      "pediatria-maternity": ["Pediatria",["pediatra","pediatria","bambini","controllo del bambino sano"],[],"especialidades"],
      "pediatria-riverside-clinic": ["Pediatria",["pediatra","pediatria","bambini","controllo del bambino sano"],[],"especialidades"],
      "pediatria-lakeview-clinic": ["Pediatria",["pediatra","pediatria","bambini","controllo del bambino sano"],[],"especialidades"],
      "nino-sano-maternity": ["Controllo del bambino sano",["controllo del bambino sano","libretto sanitario","controllo pediatrico"],[],"especialidades"],
      "peso-talla-bebes-maternity": ["Controllo del peso e dell'altezza dei neonati",["controllo del peso","controllo dell'altezza","neonati","puericultura"],[],"especialidades"],
      "guardia-pediatrica-hospital": ["Consulto spontaneo di guardia pediatrica",["guardia pediatrica","urgenza pediatrica","febbre","bambino con febbre","febbre nei bambini","neonato con febbre","bambino colpito","dolore dopo un colpo","\u00e8 caduto","si \u00e8 colpito","colpo","polso gonfio","caviglia gonfia","non alza il braccio","alzare il braccio","si \u00e8 fatto male","ustione","si \u00e8 bruciato","bruciato","acqua bollente","vesciche"],[],"especialidades"],
      "cardiologia-sampleton-hospital": ["Cardiologia",["cardiologia","cuore","elettrocardiogramma","pressione alta"],[],"especialidades"],
      "electrocardiograma-hospital": ["Elettrocardiogramma",["elettrocardiogramma","ecg"],[],"estudios"],
      "ergometria-hospital": ["Ergometria",["ergometria","prova da sforzo"],[],"estudios"],
      "marcapasos-hospital": ["Controllo pacemaker",["pacemaker","controllo pacemaker"],[],"especialidades"],
      "ecocardiograma-anexo": ["Ecocardiogramma",["ecocardiogramma","ecodoppler cardiaco"],[],"estudios"],
      "nutricion-riverside-clinic": ["Nutrizione",["nutrizione","nutrizionista","dieta","controllo del peso"],[],"especialidades"],
      "nutricion-lakeview-clinic": ["Nutrizione",["nutrizione","nutrizionista","dieta","controllo del peso"],[],"especialidades"],
      "nutricion-infantil-maternity": ["Nutrizione infantile",["nutrizione infantile","nutrizionista pediatrico"],[],"especialidades"],
      "endocrinologia-hospital": ["Endocrinologia",["endocrinologia","diabete","tiroide"],[],"especialidades"],
      "diabetes-lakeview-clinic": ["Controllo del diabete (glicemia capillare)",["glicemia","diabete","controllo dello zucchero"],[],"especialidades"],
      "podologia-lakeview-clinic": ["Podologia per piede diabetico",["podologia","piede diabetico"],[],"especialidades"],
      "ginecologia-obstetricia-maternity": ["Ginecologia e Ostetricia",["ginecologia","ostetricia","gravidanza","in gravidanza","sono incinta"],[],"especialidades"],
      "control-prenatal-maternity": ["Controllo prenatale",["controllo prenatale","gravidanza","ostetricia","in gravidanza","sono incinta","sono rimasta incinta"],[],"especialidades"],
      "pap-maternity": ["Papanicolaou (PAP)",["papanicolaou","pap","colposcopia"],[],"estudios"],
      "planificacion-familiar-riverside-clinic": ["Pianificazione familiare e contraccezione",["pianificazione familiare","contraccezione","metodi contraccettivi"],[],"especialidades"],
      "ginecologia-riverside-clinic": ["Ginecologia",["ginecologia","controllo ginecologico"],[],"especialidades"],
      "traumatologia-hospital": ["Traumatologia",["traumatologia","frattura","distorsione","traumatologo","ossa","dolore alla spalla","dolore al polso","dolore al ginocchio","dolore alla caviglia","dolore alla schiena","ginocchio","dolore al braccio","dolore alzando il braccio","infortunio sportivo","colpo","mi sono colpito","si \u00e8 colpito","polso gonfio","caviglia gonfia","gonfiore","gomito","dolore al gomito","caviglia","mi si \u00e8 piegato","distorsione","non riesce ad alzare il braccio","non alza il braccio"],[],"especialidades"],
      "yeso-fracturas-hospital": ["Gesso e controllo fratture",["gesso","controllo frattura","frattura","osso rotto"],[],"especialidades"],
      "kinesiologia-lakeview-clinic": ["Kinesiologia e riabilitazione",["kinesiologia","riabilitazione","fisioterapia"],[],"especialidades"],
      "kinesiologia-respiratoria-maternity": ["Kinesiologia respiratoria pediatrica",["chinesiologia respiratoria","bronchiolite","chinesiologia pediatrica"],[],"especialidades"],
      "odontologia-riverside-clinic": ["Odontoiatria generale",["odontoiatria","dentista","carie","pulizia dentale"],[],"especialidades"],
      "odontologia-lakeview-clinic": ["Odontoiatria generale",["odontoiatria","dentista","carie","pulizia dentale"],[],"especialidades"],
      "odontopediatria-maternity": ["Odontoiatria pediatrica",["odontoiatria pediatrica","dentista per bambini"],[],"especialidades"],
      "urgencias-odontologicas-riverside-clinic": ["Urgenze odontoiatriche",["urgenza odontoiatrica","mal di denti"],[],"especialidades"],
      "urgencias-odontologicas-lakeview-clinic": ["Urgenze odontoiatriche",["urgenza odontoiatrica","mal di denti"],[],"especialidades"],
      "otorrinolaringologia-hospital": ["Otorinolaringoiatria",["otorinolaringoiatria","orecchio","gola"],[],"especialidades"],
      "fonoaudiologia-maternity": ["Fonoaudiologia",["fonoaudiologia","linguaggio","udito","parla","voce","raucedine","disfonia","afonia","afonica","afonico"],[],"especialidades"],
      "fonoaudiologia-infantil-riverside-clinic": ["Fonoaudiologia infantile (linguaggio)",["fonoaudiologia infantile","disturbo del linguaggio","parla","non parla","pronuncia","balbetta","balbuzie"],[],"especialidades"],
      "audiometria-anexo": ["Audiometria",["audiometria","valutazione dell'udito"],[],"estudios"],
      "otoemisiones-maternity": ["Otoemissioni acustiche (screening neonatale)",["otoemissioni","screening uditivo neonatale","oea","udito","udito del beb\u00e8","orecchio del beb\u00e8","neonato","beb\u00e8","prova dell'udito","sente","ascolta"],[],"estudios"],
      "psicologia-riverside-clinic": ["Psicologia adulti",["psicologia","psicologo","salute mentale"],[],"especialidades"],
      "psicologia-lakeview-clinic": ["Psicologia adulti",["psicologia","psicologo","salute mentale"],[],"especialidades"],
      "psicologia-infantil-maternity": ["Psicologia infantile",["psicologia infantile","psicopedagogia"],[],"especialidades"],
      "psiquiatria-hospital": ["Psichiatria",["psichiatria","psichiatra"],[],"especialidades"],
      "grupo-adicciones-lakeview-clinic": ["Gruppo di supporto per dipendenze",["dipendenze","gruppo di supporto","consumo problematico"],[],"especialidades"],
      "laboratorio-anexo": ["Laboratorio",["analisi del sangue","laboratorio","analisi cliniche"],[],"estudios"],
      "radiografia-anexo": ["Radiografia",["radiografia","lastra","raggi x","rx"],[],"estudios"],
      "ecografia-general-anexo": ["Ecografia generale",["eco","ecografia","ultrasuoni"],[],"estudios"],
      "ecografia-abdominal-anexo": ["Ecografia addominale",["ecografia addominale","eco addome"],[],"estudios"],
      "ecografia-obstetrica-maternity": ["Ecografia ostetrica",["ecografia ostetrica","eco della gravidanza"],[],"estudios"],
      "mamografia-anexo": ["Mammografia",["mammografia","controllo mammario"],[],"estudios"],
      "tomografia-anexo": ["Tomografia computerizzata",["tomografia","tac","tomografia computerizzata"],[],"estudios"],
      "entrega-resultados-anexo": ["Consegna referti di laboratorio",["risultati","ritirare risultati","risultati di laboratorio"],[],"estudios"],
      "taller-gimnasia-lakeview-clinic": ["Laboratorio di ginnastica per anziani",["laboratorio di ginnastica","anziani","attivit\u00e0 fisica"],[],"consultorios"],
      "taller-estimulacion-maternity": ["Laboratorio di stimolazione precoce",["stimolazione precoce","laboratorio per neonati"],[],"consultorios"],
      "grupo-ansiedad-riverside-clinic": ["Gruppo per l'ansia",["ansia","gruppo terapeutico","angoscia"],[],"consultorios"],
      "taller-memoria-lakeview-clinic": ["Laboratorio di stimolazione cognitiva",["memoria","stimolazione cognitiva","anziani","esercitare la memoria","gruppo di memoria","persone della mia et\u00e0","dimenticanze"],[],"consultorios"],
      "cesacion-tabaquica-hospital": ["Disassuefazione dal fumo",["smettere di fumare","tabacco","disassuefazione dal fumo"],[],"consultorios"],
      "curso-embarazo-maternity": ["Corso di accompagnamento alla gravidanza",["corso di gravidanza","preparto","accompagnamento alla gravidanza","parto","preparaci\u00f3n al parto","prepararsi al parto","corso di parto","lezioni di parto"],[],"consultorios"],
      "espacio-adolescentes-riverside-clinic": ["Spazio per adolescenti",["adolescenti","spazio giovani","salute dell'adolescente"],[],"consultorios"],
      "taller-escritura-lakeview-clinic": ["Laboratorio di scrittura",["laboratorio di scrittura","scrittura","laboratorio letterario"],[],"consultorios"],
      "vacunacion-riverside-clinic": ["Vaccinazione",["vaccino","centro vaccinale","vaccinazione","calendario vaccinale","antitetanica","tetano","doppia adulti","tripla virale","epatite b","antinfluenzale","vaccino antinfluenzale","libretto dei vaccini","libretto di vaccinazione","libretto dei vaccini","libretto di vaccinazione","calendario dei vaccini"],[],"consultorios"],
      "vacunacion-lakeview-clinic": ["Vaccinazione",["vaccino","centro vaccinale","vaccinazione","antitetanica","tetano","doppia adulti","tripla virale","epatite b","antinfluenzale","vaccino antinfluenzale","libretto dei vaccini","libretto di vaccinazione","libretto dei vaccini","libretto di vaccinazione","calendario dei vaccini"],[],"consultorios"],
      "vacunacion-maternity": ["Vaccinazione",["vaccino","centro vaccinale","vaccinazione neonatale","antitetanica","tetano","doppia adulti","tripla virale","epatite b","antinfluenzale","vaccino antinfluenzale","libretto dei vaccini","libretto di vaccinazione","libretto dei vaccini","libretto di vaccinazione","calendario dei vaccini"],[],"consultorios"],
      "vacunacion-antigripal-hospital": ["Vaccinazione campagna antinfluenzale",["vaccino antinfluenzale","campagna di vaccinazione","influenza"],[],"consultorios"],
      "calendario-vacunacion-riverside-clinic": ["Controllo del calendario vaccinale",["calendario vaccinale","libretto sanitario"],[],"consultorios"],
      "dermatologia-hospital": ["Dermatologia",["dermatologia","pelle","nei"],[],"especialidades"],
      "oftalmologia-hospital": ["Oftalmologia",["oftalmologia","occhi","vista"],[],"especialidades"],
      "agudeza-visual-escolar-hospital": ["Controllo dell'acuit\u00e0 visiva scolare",["acuit\u00e0 visiva","controllo visivo scolare"],[],"especialidades"],
      "retinografia-anexo": ["Retinografia per diabetici",["retinografia","fondo oculare diabetico"],[],"estudios"],
      "urologia-hospital": ["Urologia",["urologia","prostata"],[],"especialidades"],
      "guardia-sampleton-hospital": ["Pronto Soccorso",["pronto soccorso","pronto soccorso dell'ospedale","urgenze","emergenze","incidente","dolore al petto","fiato corto","febbre","febbre alta","mal di pancia","mal di stomaco","dolore addominale","urgenza","emergenza","taglio","mi sono tagliato","taglio profondo","ferita che sanguina","sanguinamento","non smette di sanguinare","sanguina molto","emorragia","ustione","mi sono bruciato","si \u00e8 bruciato","bruciato","acqua bollente","vesciche"],[],"consultorios"],
      "ecografia-mamaria-maternity": ["Ecografia mammaria",["ecografia mammaria","eco delle mammelle"],[],"estudios"],
      "monitoreo-fetal-maternity": ["Monitoraggio fetale",["monitoraggio fetale","monitoraggio del bambino"],[],"estudios"],
      "castracion-perro-zoonosis": ["Castrazione di cane",["castrazione","cane","sterilizzazione"],[],"especialidades"],
      "castracion-gato-zoonosis": ["Castrazione di gatto",["castrazione","gatto","sterilizzazione"],[],"especialidades"],
      "antirrabica-zoonosis": ["Vaccino antirabbico",["antirabbica","rabbia","vaccino"],[],"especialidades"]
    },
    links: [
      ["telemedicina","Telemedicina","/telemedicine",["telemedicina","videoconsulto","visita virtuale","medico online","videochiamata","videochiamata","teleconsulto","consulto online","visita tramite videochiamata","assistenza da casa","consulto a distanza","febbre","tosse","muco","raffreddore","raffreddore","influenza","tonsillite","mal di gola","eruzione cutanea","brufoli","reazione cutanea","puntura","ricetta","mal di testa"]],
      ["zoonosis","Zoonosi","/zoonosis",["zoonosi","antirabbica","antirabbia","vaccino antirabbico","castrazione","sterilizzazione","microchip","microchippare","possesso responsabile","animale domestico","cane","gatto"]],
      ["donar-sangre","Donare il sangue","/blood-donation",["donare il sangue","donazione di sangue","donatore","emoterapia","banca del sangue"]],
      ["subir-orden","Carica la tua impegnativa","/upload-order",["subir orden","cargar orden","subir la orden","cargar la orden","orden m\u00e9dica","orden medica","pedido m\u00e9dico","pedido medico","orden de derivaci\u00f3n","orden de derivacion","derivaci\u00f3n","derivacion","pedido de estudio","foto de la orden","upload order","upload referral","referral","medical order"]]
    ],
    centros: [["sampleton-hospital","Sampleton Hospital"],["riverside-clinic","Riverside Clinic"],["lakeview-clinic","Lakeview Clinic"],["maternity-center","Maternity Center"],["diagnostic-center","Diagnostic Center"],["sampleton-zoonosis","Zoonosis Sampleton"]]
  },
  pt: {
    serv: {
      "medicina-general-riverside-clinic": ["Medicina geral",["cl\u00ednico geral","medicina geral","cl\u00ednica m\u00e9dica"],[],"especialidades"],
      "medicina-general-lakeview-clinic": ["Medicina geral",["cl\u00ednico geral","medicina geral","cl\u00ednica m\u00e9dica"],[],"especialidades"],
      "medicina-general-maternity": ["Medicina geral",["cl\u00ednico geral","medicina geral","cl\u00ednica m\u00e9dica"],[],"especialidades"],
      "demanda-espontanea-riverside-clinic": ["Demanda espont\u00e2nea",["demanda espont\u00e2nea","atendimento sem turno","urg\u00eancia leve","consulta de pronto-socorro"],[],"especialidades"],
      "demanda-espontanea-lakeview-clinic": ["Demanda espont\u00e2nea",["demanda espont\u00e2nea","atendimento sem turno","urg\u00eancia leve","consulta de pronto-socorro"],[],"especialidades"],
      "curaciones-riverside-clinic": ["Curativos e controle de feridas",["curativos","feridas","controle de ferida"],[],"especialidades"],
      "adulto-mayor-lakeview-clinic": ["Check-up de sa\u00fade do idoso",["geriatria","idoso","controle geri\u00e1trico","terceira idade"],[],"especialidades"],
      "enfermeria-presion-riverside-clinic": ["Enfermagem - controle de press\u00e3o arterial",["press\u00e3o","tens\u00e3o arterial","enfermagem"],[],"especialidades"],
      "enfermeria-curaciones-lakeview-clinic": ["Consulta de enfermagem e curativos",["enfermagem","curativos","injet\u00e1veis"],[],"especialidades"],
      "pediatria-maternity": ["Pediatria",["pediatra","pediatria","crian\u00e7as","puericultura (controle de crian\u00e7a saud\u00e1vel)"],[],"especialidades"],
      "pediatria-riverside-clinic": ["Pediatria",["pediatra","pediatria","crian\u00e7as","controle de rotina infantil"],[],"especialidades"],
      "pediatria-lakeview-clinic": ["Pediatria",["pediatra","pediatria","crian\u00e7as","controle de rotina infantil"],[],"especialidades"],
      "nino-sano-maternity": ["Controle de rotina infantil",["controle de rotina infantil","caderneta de sa\u00fade","controle pedi\u00e1trico"],[],"especialidades"],
      "peso-talla-bebes-maternity": ["Controle de peso e altura de beb\u00eas",["controle de peso","controle de altura","beb\u00eas","puericultura"],[],"especialidades"],
      "guardia-pediatrica-hospital": ["Consulta espont\u00e2nea de pronto-socorro pedi\u00e1trico",["pronto-socorro pedi\u00e1trico","urg\u00eancia pedi\u00e1trica","febre","crian\u00e7a com febre","febre em crian\u00e7as","beb\u00ea com febre","crian\u00e7a machucada","dor depois de um golpe","caiu","se machucou","acidente vascular cerebral","pulso inchado","tornozelo inchado","n\u00e3o levanta o bra\u00e7o","levantar o bra\u00e7o","se machucou","queimadura","se queimou","queimado","\u00e1gua fervendo","bolhas"],[],"especialidades"],
      "cardiologia-sampleton-hospital": ["Cardiologia",["cardiologia","cora\u00e7\u00e3o","eletrocardiograma","press\u00e3o alta"],[],"especialidades"],
      "electrocardiograma-hospital": ["Eletrocardiograma",["eletrocardiograma","ecg"],[],"estudios"],
      "ergometria-hospital": ["Ergometria",["ergometria","teste de esfor\u00e7o"],[],"estudios"],
      "marcapasos-hospital": ["Controle de marcapasso",["marcapasso","controle de marcapasso"],[],"especialidades"],
      "ecocardiograma-anexo": ["Ecocardiograma",["ecocardiograma","ecodoppler card\u00edaco"],[],"estudios"],
      "nutricion-riverside-clinic": ["Nutri\u00e7\u00e3o",["nutri\u00e7\u00e3o","nutricionista","dieta","controle de peso"],[],"especialidades"],
      "nutricion-lakeview-clinic": ["Nutri\u00e7\u00e3o",["nutri\u00e7\u00e3o","nutricionista","dieta","controle de peso"],[],"especialidades"],
      "nutricion-infantil-maternity": ["Nutri\u00e7\u00e3o infantil",["nutri\u00e7\u00e3o infantil","nutricionista infantil"],[],"especialidades"],
      "endocrinologia-hospital": ["Endocrinologia",["endocrinologia","diabetes","tireoide"],[],"especialidades"],
      "diabetes-lakeview-clinic": ["Controle de diabetes (glicemia capilar)",["glicemia","diabetes","controle de a\u00e7\u00facar"],[],"especialidades"],
      "podologia-lakeview-clinic": ["Podologia para p\u00e9 diab\u00e9tico",["podologia","p\u00e9 diab\u00e9tico"],[],"especialidades"],
      "ginecologia-obstetricia-maternity": ["Ginecologia e Obstetr\u00edcia",["ginecologia","obstetr\u00edcia","gravidez","gr\u00e1vida","estou gr\u00e1vida"],[],"especialidades"],
      "control-prenatal-maternity": ["Pr\u00e9-natal",["pr\u00e9-natal","gravidez","obstetr\u00edcia","gr\u00e1vida","estou gr\u00e1vida","fiquei gr\u00e1vida"],[],"especialidades"],
      "pap-maternity": ["Papanicolau (PAP)",["papanicolau","papanicolau","colposcopia"],[],"estudios"],
      "planificacion-familiar-riverside-clinic": ["Planejamento familiar e contracep\u00e7\u00e3o",["planejamento familiar","contracep\u00e7\u00e3o","m\u00e9todos contraceptivos"],[],"especialidades"],
      "ginecologia-riverside-clinic": ["Ginecologia",["ginecologia","check-up ginecol\u00f3gico"],[],"especialidades"],
      "traumatologia-hospital": ["Traumatologia",["traumatologia","fratura","entorse","traumatologista","ossos","dor no ombro","dor no pulso","dor no joelho","dor no tornozelo","dor nas costas","joelho","dor no bra\u00e7o","dor ao levantar o bra\u00e7o","les\u00e3o esportiva","acidente vascular cerebral","me machuquei","se machucou","pulso inchado","tornozelo inchado","incha\u00e7o","cotovelo","dor no cotovelo","tornozelo","torci (o p\u00e9/dobrou)","entorse","n\u00e3o consegue levantar o bra\u00e7o","n\u00e3o levanta o bra\u00e7o"],[],"especialidades"],
      "yeso-fracturas-hospital": ["Gesso e controle de fraturas",["gesso","controle de fratura","fratura","osso quebrado"],[],"especialidades"],
      "kinesiologia-lakeview-clinic": ["Kinesiologia e reabilita\u00e7\u00e3o",["kinesiologia","reabilita\u00e7\u00e3o","fisioterapia"],[],"especialidades"],
      "kinesiologia-respiratoria-maternity": ["Kinesiologia respirat\u00f3ria pedi\u00e1trica",["cinesioterapia respirat\u00f3ria","bronquiolite","cinesioterapia pedi\u00e1trica"],[],"especialidades"],
      "odontologia-riverside-clinic": ["Odontologia geral",["odontologia","dentista","c\u00e1ries","limpeza dental"],[],"especialidades"],
      "odontologia-lakeview-clinic": ["Odontologia geral",["odontologia","dentista","c\u00e1ries","limpeza dental"],[],"especialidades"],
      "odontopediatria-maternity": ["Odontopediatria",["odontopediatria","dentista infantil"],[],"especialidades"],
      "urgencias-odontologicas-riverside-clinic": ["Urg\u00eancias odontol\u00f3gicas",["urg\u00eancia odontol\u00f3gica","dor de dente"],[],"especialidades"],
      "urgencias-odontologicas-lakeview-clinic": ["Urg\u00eancias odontol\u00f3gicas",["urg\u00eancia odontol\u00f3gica","dor de dente"],[],"especialidades"],
      "otorrinolaringologia-hospital": ["Otorrinolaringologia",["otorrinolaringologia","ouvido","garganta"],[],"especialidades"],
      "fonoaudiologia-maternity": ["Fonoaudiologia",["fonoaudiologia","linguagem","audi\u00e7\u00e3o","fala","voz","rouquid\u00e3o","disfonia","afonia","af\u00f4nica","af\u00f4nico"],[],"especialidades"],
      "fonoaudiologia-infantil-riverside-clinic": ["Fonoaudiologia infantil (linguagem)",["fonoaudiologia infantil","transtorno da linguagem","fala","n\u00e3o fala","pron\u00fancia","gagueja","gagueira"],[],"especialidades"],
      "audiometria-anexo": ["Audiometria",["audiometria","avalia\u00e7\u00e3o auditiva"],[],"estudios"],
      "otoemisiones-maternity": ["Otoemiss\u00f5es ac\u00fasticas (triagem neonatal)",["otoemiss\u00f5es","triagem auditiva neonatal","peae","audi\u00e7\u00e3o","audi\u00e7\u00e3o do beb\u00ea","ouvido do beb\u00ea","rec\u00e9m-nascido","beb\u00ea","teste de audi\u00e7\u00e3o","ouve","escuta"],[],"estudios"],
      "psicologia-riverside-clinic": ["Psicologia adultos",["psicologia","psic\u00f3logo","sa\u00fade mental"],[],"especialidades"],
      "psicologia-lakeview-clinic": ["Psicologia adultos",["psicologia","psic\u00f3logo","sa\u00fade mental"],[],"especialidades"],
      "psicologia-infantil-maternity": ["Psicologia infantil",["psicologia infantil","psicopedagogia"],[],"especialidades"],
      "psiquiatria-hospital": ["Psiquiatria",["psiquiatria","psiquiatra"],[],"especialidades"],
      "grupo-adicciones-lakeview-clinic": ["Grupo de apoio para depend\u00eancia qu\u00edmica",["depend\u00eancia qu\u00edmica","grupo de apoio","consumo problem\u00e1tico"],[],"especialidades"],
      "laboratorio-anexo": ["Laborat\u00f3rio",["exame de sangue","laborat\u00f3rio","an\u00e1lises cl\u00ednicas"],[],"estudios"],
      "radiografia-anexo": ["Radiografia",["radiografia","raio-x","raios-x","raio-x"],[],"estudios"],
      "ecografia-general-anexo": ["Ecografia geral",["eco","ecografia","ultrassom"],[],"estudios"],
      "ecografia-abdominal-anexo": ["Ecografia abdominal",["ecografia abdominal","eco de abd\u00f4men"],[],"estudios"],
      "ecografia-obstetrica-maternity": ["Ecografia obst\u00e9trica",["ecografia obst\u00e9trica","eco da gravidez"],[],"estudios"],
      "mamografia-anexo": ["Mamografia",["mamografia","controle mam\u00e1rio"],[],"estudios"],
      "tomografia-anexo": ["Tomografia computadorizada",["tomografia","tac","tomografia computadorizada"],[],"estudios"],
      "entrega-resultados-anexo": ["Entrega de resultados de laborat\u00f3rio",["resultados","retirar resultados","resultados de laborat\u00f3rio"],[],"estudios"],
      "taller-gimnasia-lakeview-clinic": ["Oficina de gin\u00e1stica para idosos",["oficina de gin\u00e1stica","idosos","atividade f\u00edsica"],[],"consultorios"],
      "taller-estimulacion-maternity": ["Oficina de estimula\u00e7\u00e3o precoce",["estimula\u00e7\u00e3o precoce","oficina para beb\u00eas"],[],"consultorios"],
      "grupo-ansiedad-riverside-clinic": ["Grupo de ansiedade",["ansiedade","grupo terap\u00eautico","ang\u00fastia"],[],"consultorios"],
      "taller-memoria-lakeview-clinic": ["Oficina de estimula\u00e7\u00e3o cognitiva",["mem\u00f3ria","estimula\u00e7\u00e3o cognitiva","idosos","exercitar a mem\u00f3ria","grupo de mem\u00f3ria","pessoas da minha idade","esquecimentos"],[],"consultorios"],
      "cesacion-tabaquica-hospital": ["Cessa\u00e7\u00e3o tab\u00e1gica",["parar de fumar","tabaco","cessa\u00e7\u00e3o tab\u00e1gica"],[],"consultorios"],
      "curso-embarazo-maternity": ["Curso de acompanhamento da gravidez",["curso de gravidez","pr\u00e9-parto","acompanhamento da gravidez","parto","prepara\u00e7\u00e3o para o parto","preparar-se para o parto","curso de gestantes","aulas de parto"],[],"consultorios"],
      "espacio-adolescentes-riverside-clinic": ["Espa\u00e7o para adolescentes",["adolescentes","espa\u00e7o jovem","sa\u00fade do adolescente"],[],"consultorios"],
      "taller-escritura-lakeview-clinic": ["Oficina de escrita",["oficina de escrita","escrita","oficina liter\u00e1ria"],[],"consultorios"],
      "vacunacion-riverside-clinic": ["Vacina\u00e7\u00e3o",["vacina","centro de vacina\u00e7\u00e3o","vacina\u00e7\u00e3o","calend\u00e1rio de vacina\u00e7\u00e3o","antitet\u00e2nica","t\u00e9tano","dupla adultos","tr\u00edplice viral","hepatite b","antigripal","vacina da gripe","cart\u00e3o de vacinas","cart\u00e3o de vacina\u00e7\u00e3o","caderneta de vacinas","caderneta de vacina\u00e7\u00e3o","calend\u00e1rio de vacinas"],[],"consultorios"],
      "vacunacion-lakeview-clinic": ["Vacina\u00e7\u00e3o",["vacina","centro de vacina\u00e7\u00e3o","vacina\u00e7\u00e3o","antitet\u00e2nica","t\u00e9tano","dupla adultos","tr\u00edplice viral","hepatite b","antigripal","vacina da gripe","cart\u00e3o de vacinas","cart\u00e3o de vacina\u00e7\u00e3o","caderneta de vacinas","caderneta de vacina\u00e7\u00e3o","calend\u00e1rio de vacinas"],[],"consultorios"],
      "vacunacion-maternity": ["Vacina\u00e7\u00e3o",["vacina","centro de vacina\u00e7\u00e3o","vacina\u00e7\u00e3o de beb\u00eas","antitet\u00e2nica","t\u00e9tano","dupla adultos","tr\u00edplice viral","hepatite b","antigripal","vacina da gripe","cart\u00e3o de vacinas","cart\u00e3o de vacina\u00e7\u00e3o","caderneta de vacinas","caderneta de vacina\u00e7\u00e3o","calend\u00e1rio de vacinas"],[],"consultorios"],
      "vacunacion-antigripal-hospital": ["Vacina\u00e7\u00e3o campanha antigripal",["vacina contra a gripe","campanha de vacina\u00e7\u00e3o","gripe"],[],"consultorios"],
      "calendario-vacunacion-riverside-clinic": ["Controle do calend\u00e1rio de vacina\u00e7\u00e3o",["calend\u00e1rio de vacina\u00e7\u00e3o","caderneta sanit\u00e1ria"],[],"consultorios"],
      "dermatologia-hospital": ["Dermatologia",["dermatologia","pele","sinais"],[],"especialidades"],
      "oftalmologia-hospital": ["Oftalmologia",["oftalmologia","olhos","vis\u00e3o"],[],"especialidades"],
      "agudeza-visual-escolar-hospital": ["Controle de acuidade visual escolar",["acuidade visual","controle visual escolar"],[],"especialidades"],
      "retinografia-anexo": ["Retinografia para diab\u00e9ticos",["retinografia","fundo de olho diab\u00e9tico"],[],"estudios"],
      "urologia-hospital": ["Urologia",["urologia","pr\u00f3stata"],[],"especialidades"],
      "guardia-sampleton-hospital": ["Pronto-Socorro",["pronto-socorro","pronto-socorro do hospital","urg\u00eancias","emerg\u00eancias","acidente","dor no peito","falta de ar","febre","febre alta","dor de barriga","dor de est\u00f4mago","dor abdominal","urg\u00eancia","emerg\u00eancia","corte","cortei-me","corte profundo","ferida que sangra","sangramento","n\u00e3o para de sangrar","sangra muito","hemorragia","queimadura","me queimei","se queimou","queimado","\u00e1gua fervendo","bolhas"],[],"consultorios"],
      "ecografia-mamaria-maternity": ["Ecografia mam\u00e1ria",["ecografia mam\u00e1ria","ecografia de mamas"],[],"estudios"],
      "monitoreo-fetal-maternity": ["Monitoriza\u00e7\u00e3o fetal",["monitoriza\u00e7\u00e3o fetal","monitoriza\u00e7\u00e3o do beb\u00ea"],[],"estudios"],
      "castracion-perro-zoonosis": ["Castra\u00e7\u00e3o de c\u00e3o",["castra\u00e7\u00e3o","c\u00e3o","esteriliza\u00e7\u00e3o"],[],"especialidades"],
      "castracion-gato-zoonosis": ["Castra\u00e7\u00e3o de gato",["castra\u00e7\u00e3o","gato","esteriliza\u00e7\u00e3o"],[],"especialidades"],
      "antirrabica-zoonosis": ["Vacina antirr\u00e1bica",["antirr\u00e1bica","raiva","vacina"],[],"especialidades"]
    },
    links: [
      ["telemedicina","Telessa\u00fade","/telemedicine",["telessa\u00fade","videoconsulta","consulta virtual","m\u00e9dico on-line","videochamada","videochamada","teleconsulta","consulta on-line","consulta por videochamada","atendimento de casa","consulta a dist\u00e2ncia","febre","tosse","coriza","resfriado","resfriado","gripe","dor de garganta bacteriana","dor de garganta","erup\u00e7\u00e3o cut\u00e2nea","espinhas","rea\u00e7\u00e3o na pele","picada","receita","dor de cabe\u00e7a"]],
      ["zoonosis","Zoonoses","/zoonosis",["zoonoses","antirr\u00e1bica","antirr\u00e1bica","vacina antirr\u00e1bica","castra\u00e7\u00e3o","esteriliza\u00e7\u00e3o","microchip","microchipar","posse respons\u00e1vel","animal de estima\u00e7\u00e3o","cachorro","gato"]],
      ["donar-sangre","Doar sangue","/blood-donation",["doar sangue","doa\u00e7\u00e3o de sangue","doador","hemoterapia","banco de sangue"]],
      ["subir-orden","Envie seu pedido m\u00e9dico","/upload-order",["subir orden","cargar orden","subir la orden","cargar la orden","orden m\u00e9dica","orden medica","pedido m\u00e9dico","pedido medico","orden de derivaci\u00f3n","orden de derivacion","derivaci\u00f3n","derivacion","pedido de estudio","foto de la orden","upload order","upload referral","referral","medical order"]]
    ],
    centros: [["sampleton-hospital","Hospital Sampleton"],["riverside-clinic","Cl\u00ednica Riverside"],["lakeview-clinic","Cl\u00ednica Lakeview"],["maternity-center","Centro de Maternidade"],["diagnostic-center","Centro de Diagn\u00f3stico"],["sampleton-zoonosis","Zoonose Sampleton"]]
  },
  en: {
    serv: {
      "medicina-general-riverside-clinic": ["General medicine",["general practitioner","general medicine","internal medicine"],[],"especialidades"],
      "medicina-general-lakeview-clinic": ["General medicine",["general practitioner","general medicine","internal medicine"],[],"especialidades"],
      "medicina-general-maternity": ["General medicine",["general practitioner","general medicine","internal medicine"],[],"especialidades"],
      "demanda-espontanea-riverside-clinic": ["Walk-in",["walk-in","walk-in care","minor urgency","emergency room consultation"],[],"especialidades"],
      "demanda-espontanea-lakeview-clinic": ["Walk-in",["walk-in","walk-in care","minor urgency","emergency room consultation"],[],"especialidades"],
      "curaciones-riverside-clinic": ["Dressings and wound control",["dressings","wounds","wound check"],[],"especialidades"],
      "adulto-mayor-lakeview-clinic": ["Older adult health checkup",["geriatrics","older adult","geriatric checkup","seniors"],[],"especialidades"],
      "enfermeria-presion-riverside-clinic": ["Nursing - blood pressure check",["pressure","blood pressure","nursing"],[],"especialidades"],
      "enfermeria-curaciones-lakeview-clinic": ["Nursing consultation and wound care",["nursing","wound care","injectables"],[],"especialidades"],
      "pediatria-maternity": ["Pediatrics",["pediatrician","pediatrics","children","well-child checkup"],[],"especialidades"],
      "pediatria-riverside-clinic": ["Pediatrics",["pediatrician","pediatrics","children","well-child check-up"],[],"especialidades"],
      "pediatria-lakeview-clinic": ["Pediatrics",["pediatrician","pediatrics","children","well-child check-up"],[],"especialidades"],
      "nino-sano-maternity": ["Well-child check-up",["well-child check-up","health record booklet","pediatric check-up"],[],"especialidades"],
      "peso-talla-bebes-maternity": ["Baby weight and height check",["weight check","height check","babies","childcare and breastfeeding consultancy"],[],"especialidades"],
      "guardia-pediatrica-hospital": ["Pediatric emergency walk-in consultation",["pediatric ER","pediatric emergency","fever","child with fever","fever in children","baby with fever","injured child","pain after a blow","fell down","got hit","blow","swollen wrist","swollen ankle","can't lift the arm","lift the arm","got injured","burn","he/she burned himself/herself","burned","boiling water","blisters"],[],"especialidades"],
      "cardiologia-sampleton-hospital": ["Cardiology",["cardiology","heart","electrocardiogram","high blood pressure"],[],"especialidades"],
      "electrocardiograma-hospital": ["Electrocardiogram",["electrocardiogram","ECG"],[],"estudios"],
      "ergometria-hospital": ["Ergometry",["ergometry","stress test"],[],"estudios"],
      "marcapasos-hospital": ["Pacemaker check",["pacemaker","pacemaker check-up"],[],"especialidades"],
      "ecocardiograma-anexo": ["Echocardiogram",["echocardiogram","cardiac doppler ultrasound"],[],"estudios"],
      "nutricion-riverside-clinic": ["Nutrition",["nutrition","nutritionist","diet","weight control"],[],"especialidades"],
      "nutricion-lakeview-clinic": ["Nutrition",["nutrition","nutritionist","diet","weight control"],[],"especialidades"],
      "nutricion-infantil-maternity": ["Child nutrition",["child nutrition","pediatric nutritionist"],[],"especialidades"],
      "endocrinologia-hospital": ["Endocrinology",["endocrinology","diabetes","thyroid"],[],"especialidades"],
      "diabetes-lakeview-clinic": ["Diabetes control (capillary blood glucose)",["blood glucose","diabetes","sugar control"],[],"especialidades"],
      "podologia-lakeview-clinic": ["Podiatry for diabetic foot",["podiatry","diabetic foot"],[],"especialidades"],
      "ginecologia-obstetricia-maternity": ["Gynecology and Obstetrics",["gynecology","obstetrics","pregnancy","pregnant","I am pregnant"],[],"especialidades"],
      "control-prenatal-maternity": ["Prenatal care",["prenatal care","pregnancy","obstetrics","pregnant","I am pregnant","I got pregnant"],[],"especialidades"],
      "pap-maternity": ["Papanicolaou (PAP) test",["pap smear","pap smear","colposcopy"],[],"estudios"],
      "planificacion-familiar-riverside-clinic": ["Family planning and contraception",["family planning","contraception","contraceptive methods"],[],"especialidades"],
      "ginecologia-riverside-clinic": ["Gynecology",["gynecology","gynecological check-up"],[],"especialidades"],
      "traumatologia-hospital": ["Traumatology",["traumatology","fracture","sprain","traumatologist","bones","shoulder pain","wrist pain","knee pain","ankle pain","back pain","knee","arm pain","pain when lifting the arm","sports injury","blow","I got hit","got hit","swollen wrist","swollen ankle","swelling","elbow","elbow pain","ankle","it twisted on me","sprain","can't lift the arm","can't lift the arm"],[],"especialidades"],
      "yeso-fracturas-hospital": ["Cast and fracture control",["cast","fracture follow-up","fracture","broken bone"],[],"especialidades"],
      "kinesiologia-lakeview-clinic": ["Kinesiology and rehabilitation",["kinesiology","rehabilitation","physiotherapy"],[],"especialidades"],
      "kinesiologia-respiratoria-maternity": ["Pediatric respiratory kinesiology",["respiratory kinesiology","bronchiolitis","pediatric kinesiology"],[],"especialidades"],
      "odontologia-riverside-clinic": ["General dentistry",["dentistry","dentist","cavities","dental cleaning"],[],"especialidades"],
      "odontologia-lakeview-clinic": ["General dentistry",["dentistry","dentist","cavities","dental cleaning"],[],"especialidades"],
      "odontopediatria-maternity": ["Pediatric dentistry",["pediatric dentistry","children's dentist"],[],"especialidades"],
      "urgencias-odontologicas-riverside-clinic": ["Dental emergencies",["dental emergency","toothache"],[],"especialidades"],
      "urgencias-odontologicas-lakeview-clinic": ["Dental emergencies",["dental emergency","toothache"],[],"especialidades"],
      "otorrinolaringologia-hospital": ["Otolaryngology",["otorhinolaryngology","ear","throat"],[],"especialidades"],
      "fonoaudiologia-maternity": ["Speech therapy",["phonoaudiology","language","hearing","speaks","voice","hoarseness","dysphonia","aphonia","aphonic (feminine)","aphonic (masculine)"],[],"especialidades"],
      "fonoaudiologia-infantil-riverside-clinic": ["Child phonoaudiology (language)",["child phonoaudiology","language disorder","speaks","does not speak","pronounces","stutters","stuttering"],[],"especialidades"],
      "audiometria-anexo": ["Audiometry",["audiometry","hearing evaluation"],[],"estudios"],
      "otoemisiones-maternity": ["Acoustic otoemissions (newborn screening)",["otoemissions","newborn hearing screening","oae","hearing","baby's hearing","baby's ear","newborn","baby","hearing test","hears","listens"],[],"estudios"],
      "psicologia-riverside-clinic": ["Adult psychology",["psychology","psychologist","mental health"],[],"especialidades"],
      "psicologia-lakeview-clinic": ["Adult psychology",["psychology","psychologist","mental health"],[],"especialidades"],
      "psicologia-infantil-maternity": ["Child psychology",["child psychology","psychopedagogy"],[],"especialidades"],
      "psiquiatria-hospital": ["Psychiatry",["psychiatry","psychiatrist"],[],"especialidades"],
      "grupo-adicciones-lakeview-clinic": ["Addiction support group",["addictions","support group","problematic substance use"],[],"especialidades"],
      "laboratorio-anexo": ["Laboratory",["blood test","laboratory","clinical analysis"],[],"estudios"],
      "radiografia-anexo": ["X-ray",["radiography","x-ray","x-rays","X-ray"],[],"estudios"],
      "ecografia-general-anexo": ["General ultrasound",["echo","ultrasound","ultrasound"],[],"estudios"],
      "ecografia-abdominal-anexo": ["Abdominal ultrasound",["abdominal ultrasound","abdomen echo"],[],"estudios"],
      "ecografia-obstetrica-maternity": ["Obstetric ultrasound",["obstetric ultrasound","pregnancy ultrasound"],[],"estudios"],
      "mamografia-anexo": ["Mammography",["mammography","breast screening"],[],"estudios"],
      "tomografia-anexo": ["Computed tomography",["tomography","ct scan","computed tomography"],[],"estudios"],
      "entrega-resultados-anexo": ["Delivery of laboratory results",["results","pick up results","laboratory results"],[],"estudios"],
      "taller-gimnasia-lakeview-clinic": ["Gymnastics workshop for older adults",["gymnastics workshop","older adults","physical activity"],[],"consultorios"],
      "taller-estimulacion-maternity": ["Early stimulation workshop",["early stimulation","workshop for babies"],[],"consultorios"],
      "grupo-ansiedad-riverside-clinic": ["Anxiety group",["anxiety","therapeutic group","anguish"],[],"consultorios"],
      "taller-memoria-lakeview-clinic": ["Cognitive stimulation workshop",["memory","cognitive stimulation","older adults","exercise the memory","memory group","people my age","forgetfulness"],[],"consultorios"],
      "cesacion-tabaquica-hospital": ["Smoking cessation",["quit smoking","tobacco","smoking cessation"],[],"consultorios"],
      "curso-embarazo-maternity": ["Pregnancy support course",["pregnancy course","prenatal classes","pregnancy support","childbirth","childbirth preparation","preparing for childbirth","childbirth course","childbirth classes"],[],"consultorios"],
      "espacio-adolescentes-riverside-clinic": ["Space for adolescents",["adolescents","youth space","adolescent health"],[],"consultorios"],
      "taller-escritura-lakeview-clinic": ["Writing workshop",["writing workshop","writing","literary workshop"],[],"consultorios"],
      "vacunacion-riverside-clinic": ["Vaccination",["vaccine","vaccination center","vaccination","vaccination schedule","tetanus vaccine","tetanus","double adult","MMR (triple viral)","hepatitis B","flu vaccine","flu shot","vaccination card","vaccination card","vaccination booklet","vaccination booklet","vaccination schedule"],[],"consultorios"],
      "vacunacion-lakeview-clinic": ["Vaccination",["vaccine","vaccination center","vaccination","tetanus vaccine","tetanus","double adult","MMR (triple viral)","hepatitis B","flu vaccine","flu shot","vaccination card","vaccination card","vaccination booklet","vaccination booklet","vaccination schedule"],[],"consultorios"],
      "vacunacion-maternity": ["Vaccination",["vaccine","vaccination center","baby vaccination","tetanus vaccine","tetanus","double adult","MMR (triple viral)","hepatitis B","flu vaccine","flu shot","vaccination card","vaccination card","vaccination booklet","vaccination booklet","vaccination schedule"],[],"consultorios"],
      "vacunacion-antigripal-hospital": ["Flu campaign vaccination",["flu vaccine","vaccination campaign","flu"],[],"consultorios"],
      "calendario-vacunacion-riverside-clinic": ["Vaccination schedule check",["vaccination schedule","health record booklet"],[],"consultorios"],
      "dermatologia-hospital": ["Dermatology",["dermatology","skin","moles"],[],"especialidades"],
      "oftalmologia-hospital": ["Ophthalmology",["ophthalmology","eyes","vision"],[],"especialidades"],
      "agudeza-visual-escolar-hospital": ["School visual acuity check",["visual acuity","school vision screening"],[],"especialidades"],
      "retinografia-anexo": ["Retinography for diabetics",["retinography","diabetic fundus exam"],[],"estudios"],
      "urologia-hospital": ["Urology",["urology","prostate"],[],"especialidades"],
      "guardia-sampleton-hospital": ["Emergency Room",["emergency room","hospital emergency room","urgent care","emergencies","accident","chest pain","shortness of breath","fever","high fever","belly pain","stomach pain","abdominal pain","urgency","emergency","cut","I cut myself","deep cut","wound that bleeds","bleeding","it won't stop bleeding","it bleeds a lot","hemorrhage","burn","I burned myself","he/she burned himself/herself","burned","boiling water","blisters"],[],"consultorios"],
      "ecografia-mamaria-maternity": ["Breast ultrasound",["breast ultrasound","breast ultrasound"],[],"estudios"],
      "monitoreo-fetal-maternity": ["Fetal monitoring",["fetal monitoring","baby monitoring"],[],"estudios"],
      "castracion-perro-zoonosis": ["Dog neutering",["neutering","dog","sterilization"],[],"especialidades"],
      "castracion-gato-zoonosis": ["Cat neutering",["neutering","cat","sterilization"],[],"especialidades"],
      "antirrabica-zoonosis": ["Rabies vaccine",["anti-rabies","rabies","vaccine"],[],"especialidades"]
    },
    links: [
      ["telemedicina","Telemedicine","/telemedicine",["telemedicine","video consultation","virtual consultation","online doctor","video call","video call","teleconsultation","online consultation","video call consultation","care from home","remote consultation","fever","cough","runny nose","cold","cold","flu","tonsillitis","sore throat","rash","pimples","skin reaction","bite or sting","prescription","headache"]],
      ["zoonosis","Zoonosis","/zoonosis",["zoonosis","rabies","anti-rabies","rabies vaccine","neutering","spaying","microchip","microchipping","responsible pet ownership","pet","dog","cat"]],
      ["donar-sangre","Donate blood","/blood-donation",["donate blood","blood donation","donor","hemotherapy","blood bank"]],
      ["subir-orden","Upload referral","/upload-order",["subir orden","cargar orden","subir la orden","cargar la orden","orden m\u00e9dica","orden medica","pedido m\u00e9dico","pedido medico","orden de derivaci\u00f3n","orden de derivacion","derivaci\u00f3n","derivacion","pedido de estudio","foto de la orden","upload order","upload referral","referral","medical order"]]
    ],
    centros: [["sampleton-hospital","Sampleton Hospital"],["riverside-clinic","Riverside Clinic"],["lakeview-clinic","Lakeview Clinic"],["maternity-center","Maternity Center"],["diagnostic-center","Diagnostic Center"],["sampleton-zoonosis","Zoonosis Sampleton"]]
  }
};

export function catalogo(lang, cambiar) {
  const L = SERVIDO[lang];
  const SERV = PACK.map((s) => {
    const r = Object.assign({}, s, { palabras: (s.palabras || []).slice() });
    const t = L && L.serv[s.id];
    if (t) {
      r.nombre = t[0];
      r.palabras = t[1].slice();
      r.palabras_excluidas = Array.isArray(t[2]) ? t[2] : [];
      if (t[3]) r.categoria = t[3];
    }
    return r;
  });
  if (cambiar) cambiar(SERV);
  // a link row says its centre by `slug_centro` and that it is a link by
  // `enlace`, as the page's enlaceRow (a centre row has `slug_centro` alone)
  const LINKS = L ? L.links.map((e) => ({ enlace: true, id: e[0], nombre: e[1], href: e[2], palabras: e[3], slug_centro: CENTRO_DE_ENLACE[e[0]] || "" }))
    : ENLACES_ES.map((e) => ({ enlace: true, id: e.id, nombre: e.nombre, href: e.href, palabras: e.palabras || [], slug_centro: e.centro || "" }));
  const CENT = L ? L.centros.map((c) => ({ slug: c[0], name: c[1], animales: !!ANIMALES[c[0]] })) : CENTROS_ES;
  return { lang, SERV, LINKS, CENT };
}

/* templates/index.html renderResultados, step by step (doctors aside: the
   demo's doctors are not part of the fixture). Returns what the results table
   shows, in its order: "svc:<id>" and "lnk:<name>". `apto(row)`: the
   visitor's own eligibility (the page's aptoEdad), every row by default.
   `apertura(row)`: the page's Listing.aperturaWalkin, passed by a test that
   fixes the clock (round 44, D); without it the walk-ins keep their order,
   so the other tests do not depend on today's date. */
export function inicio(cat, q0, apto, apertura) {
  globalThis.document = { documentElement: { lang: cat.lang } };
  const { SERV, LINKS, CENT } = cat;
  const CM = {};
  CENT.forEach((c) => { CM[c.slug] = c; });
  const campoServicio = (s) => { const c = CM[s.centro] || {}; return { principal: [s.nombre], resto: [s.categoria, c.name, c.address, s.sede, s.horario].concat(s.palabras || []), enteras: s.palabras || [], excluidas: s.palabras_excluidas || [] }; };
  const campoEnlace = (e) => ({ principal: [e.nombre], resto: e.palabras || [], enteras: e.palabras || [], excluidas: e.palabras_excluidas || [] });
  const vocabServicio = (s) => ({ principal: [s.nombre], resto: [s.categoria].concat(s.palabras || []) });
  const buscarTodo = (q, ajena) => {
    const o = ajena ? { ajena: true } : null;
    const lnks = S.buscar(LINKS, q, campoEnlace, null, o);
    const vistos = {};
    lnks.forEach((r) => { vistos[r.href] = true; });
    const cens = S.buscar(CENT.map(S.centroRow), q, S.centroCampos).filter((r) => !vistos[r.href]);
    return { svs: S.buscar(SERV, q, campoServicio, null, o), lnks: lnks.concat(cens) };
  };
  const vacio = (r) => !r.svs.length && !r.lnks.length;
  const q = S.norm(q0);
  const qt = S.sinTiempo(q);
  let r = qt ? buscarTodo(qt) : null;
  if (!r || vacio(r)) r = buscarTodo(q);
  let sugerido = null;
  if (vacio(r)) {
    const q2 = S.sugerirQuery([{ rows: SERV, getCampos: vocabServicio }], q);
    if (q2) { const r2 = buscarTodo(q2); if (!vacio(r2)) { r = r2; sugerido = q2; } }
  }
  // `perdida`: the miss the search log keeps (the page's ULTIMOS_RES = 0),
  // the first retry's alone; `reducido`: read shortened by either retry
  let reducido = false, perdida = false;
  const ajena = !!S.pedidoDeOtro(q);
  const vistos = new Map();
  const todoDe = (w, resto) => {
    const k = (resto ? "\n" : "") + w;
    let v = vistos.get(k);
    if (!v) vistos.set(k, v = { x: buscarTodo(w, !!resto) });
    return v;
  };
  if (!sugerido && vacio(r)) {
    const mas = {};
    const q3 = S.reducirQuery(q, (w) => {
      const x = todoDe(w).x;
      const n = x.svs.length + x.lnks.length;
      let tier = null, persona = false;
      [[SERV, campoServicio], [LINKS, campoEnlace]].forEach((c) => {
        const top = n && S.buscarConPuntaje(c[0], w, c[1])[0];
        if (top && (tier == null || top.score < tier)) {
          tier = top.score;
          persona = c[0] === LINKS && !!top.row && top.row.id === "subir-orden";
        }
      });
      return { n, tier, persona, filas: x.svs.concat(x.lnks.map((l) => "lnk:" + l.href)),
               enteras: S.filasEnteras(x.svs, w, campoServicio) };
    }, null, mas);
    if (q3) { r = todoDe(q3, ajena).x; sugerido = q3; reducido = true; }
    if (q3) perdida = true;
    if (q3 && mas.tambien) {
      const r4 = todoDe(mas.tambien, ajena).x;
      const ya = {};
      r.lnks.forEach((x) => { ya[x.href] = true; });
      r = { svs: r.svs.concat(r4.svs.filter((y) => !r.svs.includes(y))),
            lnks: r.lnks.concat(r4.lnks.filter((x) => !ya[x.href])) };
    }
  }
  // a link that is a centre's own page never hides that centre's services
  // (round 43, J2): the page's one pass, under the page's one condition
  const deEnlaces = (!sugerido || reducido) && S.conServiciosDeEnlaces ? S.conServiciosDeEnlaces(
    r, q, (w, a) => todoDe(w, a).x, SERV, campoServicio, ajena) : null;
  if (deEnlaces) {
    r = deEnlaces.r;
    sugerido = deEnlaces.q;
    reducido = true;
  }
  let svs = r.svs;
  if (reducido) {
    const pf = S.porFrases(SERV, q, (s) => s.palabras).filter((s) => svs.indexOf(s) === -1);
    if (pf.length) svs = S.conFrases(svs, pf, q, (s) => s.nombre, null, campoServicio);
  }
  // a first row with no turno to offer now never hides the bookable row that
  // does the same job (usability round 53, J1)
  if (S.sinTurnoNoTapa) svs = S.sinTurnoNoTapa(svs, SERV.filter(apto || (() => true)), q, campoServicio);
  const hallados = svs;
  svs = S.conVariantes(svs, SERV, apto || (() => true), q);
  svs = S.porEdad(svs, q, (s) => s.nombre, null, hallados);
  svs = S.porCentroNombrado(svs, q, CENT, null, apertura || null);
  if (S.abiertaAntes) svs = S.abiertaAntes(svs, q, campoServicio, null, L.abiertaSiempre);
  // «médico sin turno»: the walk-ins first (round 40, J5)
  if (S.sinTurnoAntes) svs = S.sinTurnoAntes(svs, q, SERV);
  // «no tengo orden»: the rows asked for without an order first (round 44, H)
  if (S.sinOrdenAntes) svs = S.sinOrdenAntes(svs, q);
  // the table: links first, but an emergency's guards above them
  const n = S.guardiasPrimero ? S.guardiasPrimero(svs, q) : 0;
  let filas = svs.slice(0, n).concat(r.lnks, svs.slice(n));
  // a sentence about a person: what is for animals last (round 37, J5)
  if (S.humanosAntes) filas = S.humanosAntes(filas, q, CENT, null, SERV);
  const fuera = filas.map((x) => (svs.includes(x) ? "svc:" + x.id : "lnk:" + x.nombre));
  fuera.perdida = perdida;
  return fuera;
}
