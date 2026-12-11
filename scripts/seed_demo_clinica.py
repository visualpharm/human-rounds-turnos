"""scripts/seed_demo_clinica.py — the clinical content of the demo doctor's day.

`seed_demo_all._CASOS_MARCADOS` holds, by position, what each of the doctor's
other patients of the day came for (triage, the day list's line, the first
answer of the questionnaire). This module holds the rest of the same visit, by
the same position, so the consultation screen of every patient reads as a
visit and not as an empty form (the product owner, 2026-11-29):

  mas      the questionnaire after the first answer, (question, answer) pairs;
  puntos   the AI's brief for the doctor, most important first;
  dif      the AI's differential, (diagnosis id of the demo catalog, weight);
  sug      the studies the AI suggests, ids of the demo catalog;
  examen   what the doctor found (the «Objective» of a seen patient);
  dx       the diagnoses the doctor confirmed, catalog ids;
  est      the studies ordered: a catalog id, or a label of the doctor's own;
  der      the referrals, catalog ids;
  med      the prescription, (drug, dose, frequency, duration);
  notas    the instructions the patient leaves with.

Fictional, written by hand, in English: the demo stores its clinical text in
English (`app/ai/output_lang`, decision 2026-11-28). Each case fits an age
band and, where it matters, a sex (`EDADES`, `SOLO`): a patient gets a case
that fits (`case_for`), and a child's doses go by weight (`for_age`). `examen`..`notas` are written only for a patient the
seed marks as seen; the others keep the doctor's form empty, with the AI's
suggestions beside it (the clinician-choice contract, 2026-10-21).
"""

_Q_DESDE = "When did it start, and has it changed since?"
_Q_OTROS = "Have you noticed any other symptoms?"
_Q_MEDS = "Do you take any medication, and do you have allergies?"
_Q_ANTES = "Has this happened to you before?"

CASOS = (
    # 0 — sore throat
    dict(
        mas=((_Q_OTROS, "A runny nose and a little cough. I can swallow and breathe fine."),
             (_Q_MEDS, "Only paracetamol when the fever comes. No allergies that I know of."),
             ("Is anyone around you sick?", "Yes, two people at home had a cold last week.")),
        puntos=("Sore throat for three days with evening fever up to 37.8 °C, runny nose and mild cough.",
                "Swallows and breathes without trouble; sick contacts at home.",
                "Takes paracetamol as needed; no known allergies."),
        dif=(("mg-faringitis", 0.6), ("mg-iras", 0.3), ("mg-amigdalitis", 0.1)),
        sug=(),
        examen="Temp 37.4 °C, BP 118/76, HR 82. Red pharynx without exudate, tonsils not enlarged, "
               "small tender neck nodes. Clear lungs.",
        dx=("mg-faringitis",), est=(), der=(),
        med=(("Paracetamol", "500 mg", "every 8 h", "3 days"),),
        notas="Fluids and rest. Come back if the fever lasts more than 48 hours, "
              "or if swallowing or breathing gets difficult."),
    # 1 — low back pain
    dict(
        mas=(("Does the pain travel down a leg, or do you feel numbness or weakness?",
              "No. It stays in the lower back. My legs feel normal."),
             ("Any trouble passing urine or stool, or any fever?", "No, none of that."),
             (_Q_MEDS, "Ibuprofen 400 mg twice a day since it started. It helps a little. No allergies.")),
        puntos=("Lower back pain for a week after lifting boxes, worse on bending.",
                "No leg pain, numbness or weakness; no bladder or bowel trouble, no fever.",
                "Takes ibuprofen 400 mg twice a day with partial relief."),
        dif=(("mg-lumbalgia", 0.75), ("mg-ciatica", 0.2), ("mg-itu", 0.05)),
        sug=(),
        examen="BP 124/80, HR 76. Tender paraspinal muscles L3–L5 on both sides, limited forward bend. "
               "Straight leg raise negative; strength, reflexes and sensation normal in both legs.",
        dx=("mg-lumbalgia",), est=(), der=("kinesiologia",),
        med=(("Ibuprofen", "400 mg", "every 8 h", "5 days"),
             ("Omeprazole", "20 mg", "every 24 h (morning)", "5 days")),
        notas="Stay active, avoid lifting for two weeks, local heat. Come back at once with numbness, "
              "leg weakness or trouble passing urine."),
    # 2 — blood pressure follow-up
    dict(
        mas=(("Have you had headaches, chest pain, shortness of breath or swollen ankles?",
              "No. I feel well."),
             (_Q_MEDS, "Losartan 50 mg every morning. I do not miss doses. No allergies."),
             ("How are your salt intake and exercise?", "I cut down on salt and I walk half an hour most days.")),
        puntos=("Hypertension follow-up; home readings around 130/85 mmHg on losartan 50 mg daily.",
                "No headache, chest pain, breathlessness or ankle swelling; good adherence.",
                "Low-salt diet and daily walks. Last blood tests more than a year ago."),
        dif=(("mg-hta", 0.9), ("mg-dislipemia", 0.1)),
        sug=("glucemia", "orina", "ecg"),
        examen="BP 132/84 (second reading 128/82), HR 70, BMI 27. Regular heart sounds, no murmurs. "
               "Clear lungs, no ankle edema.",
        dx=("mg-hta",), est=("glucemia", "orina", "ecg", "Lipid profile, creatinine and potassium"), der=(),
        med=(("Losartan", "50 mg", "every 24 h (morning)", "90 days"),),
        notas="Same dose. Keep the home readings twice a week and bring the notebook. "
              "Blood tests fasting; control in three months with the results."),
    # 3 — dry cough
    dict(
        mas=((_Q_OTROS, "Sometimes my chest whistles at night. No fever, no weight loss, no blood."),
             ("Do you get heartburn, or a drip at the back of your throat?",
              "Some heartburn after dinner. My nose is not blocked."),
             (_Q_MEDS, "No regular medication. I never smoked. No allergies.")),
        puntos=("Dry cough for three weeks, worse at night, with occasional wheeze.",
                "Heartburn after dinner; no fever, weight loss or blood in sputum.",
                "Non-smoker, no regular medication."),
        dif=(("mg-asma", 0.45), ("mg-erge", 0.3), ("mg-tos-cronica", 0.15), ("mg-neumonia", 0.1)),
        sug=("rx-torax",),
        examen="Temp 36.5 °C, SpO2 98 %, RR 16. Scattered end-expiratory wheeze in both bases, "
               "no crackles. Throat clear.",
        dx=("mg-asma", "mg-erge"), est=("rx-torax", "Spirometry with bronchodilator test"), der=("neumonologia",),
        med=(("Salbutamol inhaler", "2 puffs (200 mcg)", "as needed", "30 days"),
             ("Omeprazole", "20 mg", "every 24 h (morning)", "30 days")),
        notas="Light dinner three hours before bed, raise the head of the bed. "
              "Bring the X-ray and the spirometry in two weeks."),
    # 4 — forearm rash
    dict(
        mas=(("Is the rash anywhere else, and do you have blisters or swelling of the face?",
              "Only the forearms. Small red bumps, no blisters. My face is fine."),
             (_Q_ANTES, "Something similar years ago with a new soap."),
             (_Q_MEDS, "No medication. No known allergies.")),
        puntos=("Itchy red rash on both forearms for five days, started after a new laundry detergent.",
                "No blisters, no facial swelling, no fever; rest of the skin clear.",
                "A similar reaction to a soap years ago."),
        dif=(("mg-dermatitis-contacto", 0.7), ("mg-eccema", 0.25), ("mg-picadura", 0.05)),
        sug=(),
        examen="Afebrile. Red, slightly raised patches with fine scale on the inner side of both forearms, "
               "scratch marks, no blisters or weeping. No mucosal lesions.",
        dx=("mg-dermatitis-contacto",), est=(), der=(),
        med=(("Hydrocortisone cream 1 %", "thin layer", "every 12 h", "7 days"),
             ("Loratadine", "10 mg", "every 24 h", "7 days")),
        notas="Go back to the previous detergent and rinse the clothes twice. "
              "Come back if it spreads or does not improve in a week."),
    # 5 — severe headache with vomiting
    dict(
        mas=(("Did it start suddenly, like a blow, or build up?",
              "It built up over an hour. It throbs on the right side."),
             ("Any fever, stiff neck, weakness, trouble speaking or seeing?",
              "No fever. My neck moves fine. I see normally, only light bothers me."),
             (_Q_MEDS, "I took paracetamol 1 g and vomited it. No regular medication, no allergies.")),
        puntos=("Severe throbbing right-sided headache since this morning with vomiting and photophobia; first episode.",
                "Gradual onset over an hour; no fever, neck stiffness, weakness, speech or vision change.",
                "Vomited paracetamol 1 g; no regular medication."),
        dif=(("mg-migrana", 0.65), ("mg-cefalea-tensional", 0.2), ("mg-cefalea", 0.15)),
        sug=(),
        examen="BP 128/82, HR 88, temp 36.6 °C. Alert and oriented. Supple neck, pupils equal and reactive, "
               "fundi normal, cranial nerves, strength and gait normal.",
        dx=("mg-migrana",), est=(), der=(),
        med=(("Metoclopramide", "10 mg", "single dose", "today"),
             ("Naproxen", "500 mg", "every 12 h", "2 days"),
             ("Sumatriptan", "50 mg", "as needed", "at the start of an attack")),
        notas="Rest in a dark room and drink fluids. Go to the emergency room if the pain becomes "
              "the worst ever, or with fever, stiff neck, weakness or confusion."),
    # 6 — twisted ankle
    dict(
        mas=(("Could you walk right after it happened, and can you put weight on it now?",
              "Yes, I walked home. I can stand on it, it just hurts."),
             ("Where exactly does it hurt?", "On the outer side, below the ankle bone."),
             (_Q_MEDS, "Ice and one ibuprofen yesterday. No allergies.")),
        puntos=("Left ankle twisted inward two days ago; mild swelling on the outer side.",
                "Could bear weight at once and can now; pain below the outer ankle bone.",
                "Used ice and one dose of ibuprofen."),
        dif=(("mg-esguince-tobillo", 0.85), ("mg-fractura-tobillo", 0.15)),
        sug=(),
        examen="Mild swelling and a small bruise under the left lateral malleolus. Tender over the anterior "
               "talofibular ligament; no bone tenderness at either malleolus or the base of the fifth "
               "metatarsal. Stable joint, walks four steps.",
        dx=("mg-esguince-tobillo",), est=(), der=("kinesiologia",),
        med=(("Ibuprofen", "400 mg", "every 8 h", "5 days"),),
        notas="Elastic bandage by day, ice 15 minutes three times a day, leg up at rest. "
              "No X-ray needed today. Back to sport in two to three weeks."),
    # 7 — burning stomach pain
    dict(
        mas=(("Any black stools, vomiting of blood, weight loss or trouble swallowing?",
              "No, none of those."),
             ("How often do you take ibuprofen, and why?",
              "Almost every day for two months, for a sore shoulder. 600 mg."),
             ("Do you smoke or drink alcohol?", "I do not smoke. A glass of wine with dinner.")),
        puntos=("Burning upper stomach pain after meals for a month.",
                "Ibuprofen 600 mg almost daily for two months.",
                "No black stools, vomiting of blood, weight loss or trouble swallowing."),
        dif=(("mg-gastritis", 0.6), ("mg-ulcera", 0.2), ("mg-dispepsia", 0.15), ("mg-erge", 0.05)),
        sug=("hemograma",),
        examen="BP 122/78, HR 74. Soft abdomen, tender in the epigastrium on deep pressure, "
               "no guarding, no masses. Not pale.",
        dx=("mg-gastritis",), est=("hemograma", "Stool antigen test for Helicobacter pylori"), der=(),
        med=(("Omeprazole", "20 mg", "every 24 h (morning)", "28 days"),
             ("Paracetamol", "500 mg", "every 8 h", "as needed, instead of ibuprofen")),
        notas="Stop ibuprofen. Smaller meals, no alcohol for a month. Come back at once with black stools "
              "or vomiting; control in four weeks with the results."),
    # 8 — ear pain after a swim
    dict(
        mas=(("Is your hearing reduced, or does anything come out of the ear?",
              "It feels a bit blocked. Nothing comes out."),
             ("Does it hurt when you touch or pull the ear?", "Yes, a lot when I press in front of it."),
             (_Q_MEDS, "No medication. I cleaned it with a cotton swab. No allergies.")),
        puntos=("Right ear pain for two days after swimming in a pool; ear feels blocked.",
                "Pain on touching the ear; no discharge, no fever.",
                "Used cotton swabs."),
        dif=(("mg-otitis-externa", 0.8), ("mg-otitis-media", 0.2)),
        sug=(),
        examen="Afebrile. Right ear canal red and swollen, pain on pulling the pinna and pressing the tragus; "
               "eardrum intact and pearly. Left ear normal.",
        dx=("mg-otitis-externa",), est=(), der=(),
        med=(("Ciprofloxacin with hydrocortisone ear drops", "3 drops in the right ear", "every 12 h", "7 days"),
             ("Paracetamol", "500 mg", "every 8 h", "3 days")),
        notas="Keep the ear dry for ten days, no swimming and no cotton swabs. "
              "Come back if the pain grows or fever appears."),
    # 9 — seasonal allergy
    dict(
        mas=((_Q_ANTES, "Every spring, for years."),
             ("Any wheezing, cough or trouble breathing?", "No. Only the nose and the eyes."),
             (_Q_MEDS, "Loratadine 10 mg in the morning for a week. It helps but not enough. No allergies to medication.")),
        puntos=("Sneezing, watery nose and itchy eyes for two weeks, every spring.",
                "No wheeze, cough or breathlessness.",
                "Loratadine 10 mg daily gives partial relief."),
        dif=(("mg-rinitis-alergica", 0.9), ("mg-iras", 0.1)),
        sug=(),
        examen="Pale, swollen nasal lining with clear discharge, red conjunctivae on both sides. "
               "Clear lungs, SpO2 99 %.",
        dx=("mg-rinitis-alergica",), est=(), der=(),
        med=(("Budesonide nasal spray", "2 sprays in each nostril (64 mcg each)", "every 24 h (morning)", "30 days"),
             ("Loratadine", "10 mg", "every 24 h", "30 days")),
        notas="Windows closed in the morning, rinse the nose with saline at night. "
              "The spray reaches full effect in a week."),
    # 10 — fatigue
    dict(
        mas=(("How is your mood, and do you still enjoy the things you like?",
              "I am not sad. I just have no energy."),
             ("Any heavy periods or blood loss, cold intolerance, hair loss or weight change?",
              "I feel cold more than before. My weight is the same."),
             (_Q_MEDS, "No medication. I eat little red meat. No allergies.")),
        puntos=("Tiredness and weakness for two months with poor sleep.",
                "Feels colder than before; weight stable, mood preserved.",
                "Eats little red meat; no medication."),
        dif=(("mg-anemia", 0.4), ("mg-hipotiroidismo", 0.3), ("mg-insomnio", 0.2), ("mg-depresion", 0.1)),
        sug=("hemograma", "glucemia"),
        examen="BP 110/70, HR 88, BMI 23. Slightly pale conjunctivae. Thyroid not enlarged. "
               "Heart and lungs normal, no enlarged nodes.",
        dx=("mg-fatiga",), est=("hemograma", "glucemia", "Ferritin, TSH and vitamin B12"), der=(),
        med=(),
        notas="No treatment until the results. Regular sleep hours, no screens in bed. "
              "Control in ten days with the blood tests."),
    # 11 — routine check-up
    dict(
        mas=(("Do you have any chronic condition, or does one run in your family?",
              "I am healthy. My father has diabetes."),
             ("Do you smoke, drink alcohol or exercise?", "I do not smoke. I run twice a week."),
             (_Q_MEDS, "No medication, no allergies. My tetanus shot is more than ten years old.")),
        puntos=("Yearly check-up, no complaints.",
                "Father with type 2 diabetes; non-smoker, exercises twice a week.",
                "Tetanus booster overdue."),
        dif=(("mg-control", 1.0),),
        sug=("hemograma", "glucemia", "orina"),
        examen="BP 118/74, HR 64, BMI 24. Heart, lungs, abdomen and skin normal.",
        dx=("mg-control",), est=("hemograma", "glucemia", "orina", "Lipid profile"), der=(),
        med=(),
        notas="Tetanus–diphtheria booster at the vaccination room today. "
              "Results in a week; next check-up in a year if they are normal."),
    # 12 — burning when urinating
    dict(
        mas=(("Any fever, chills, back pain or blood in the urine?",
              "No fever and no back pain. The urine is cloudy."),
             (_Q_ANTES, "Once, two years ago. It went away with antibiotics."),
             (_Q_MEDS, "No medication. No allergies.")),
        puntos=("Burning and frequent urination for two days, cloudy urine.",
                "No fever, chills or flank pain; one similar episode two years ago.",
                "No medication, no allergies."),
        dif=(("mg-cistitis", 0.8), ("mg-itu", 0.2)),
        sug=("orina",),
        examen="Temp 36.7 °C, BP 116/72. Mild tenderness above the pubis, no flank tenderness on percussion. "
               "Urine dipstick: leukocytes ++, nitrites +.",
        dx=("mg-cistitis",), est=("orina", "Urine culture"), der=(),
        med=(("Nitrofurantoin", "100 mg", "every 12 h", "5 days"),),
        notas="Two litres of water a day. Come back with fever, back pain or if it burns after three days "
              "of treatment."),
    # 13 — dizziness on standing
    dict(
        mas=(("Does the room spin, or do you feel you might faint? Did you ever pass out?",
              "It goes dark for a few seconds. I never fainted."),
             ("Any palpitations, chest pain or black stools?", "No."),
             (_Q_MEDS, "No medication. It has been hot and I drink maybe two glasses of water a day.")),
        puntos=("Light-headed for a few seconds on standing up, this week; never fainted.",
                "Drinks about two glasses of water a day in hot weather.",
                "No palpitations, chest pain or black stools; no medication."),
        dif=(("mg-hipotension-ortostatica", 0.6), ("mg-deshidratacion", 0.3), ("mg-anemia", 0.1)),
        sug=("hemograma", "ecg"),
        examen="Lying: BP 118/74, HR 72. Standing at 3 min: BP 100/66, HR 92, with the usual dizziness. "
               "Dry tongue. Regular heart sounds, no murmurs.",
        dx=("mg-hipotension-ortostatica",), est=("hemograma", "ecg"), der=(),
        med=(),
        notas="Two litres of fluids a day, more in the heat. Stand up in two steps: sit first, then stand. "
              "Come back if you faint or the dizziness continues after a week."),
    # 14 — insomnia
    dict(
        mas=(("How long does it take you to fall asleep, and do you wake during the night?",
              "More than an hour. Once asleep I sleep until the alarm."),
             ("How is your mood during the day?", "Worried about work, a bit irritable. I am not sad."),
             ("Coffee, alcohol or screens in the evening?", "Two coffees after lunch and my phone in bed.")),
        puntos=("Takes over an hour to fall asleep for three weeks; sleeps through once asleep.",
                "Work stress, irritable by day, mood otherwise preserved.",
                "Coffee in the afternoon and phone in bed; no medication."),
        dif=(("mg-insomnio", 0.7), ("mg-ansiedad", 0.25), ("mg-depresion", 0.05)),
        sug=(),
        examen="BP 120/78, HR 76. Calm, good eye contact, normal speech and mood. "
               "Thyroid not enlarged, no tremor.",
        dx=("mg-insomnio",), est=(), der=("salud-mental",),
        med=(("Melatonin", "3 mg", "every 24 h (night)", "30 days"),),
        notas="No coffee after noon, phone out of the bedroom, same bedtime every day. "
              "If you cannot sleep after 20 minutes, get up and read until sleepy."),
    # 15 — changing mole
    dict(
        mas=(("Does it itch, hurt or bleed? Are its borders even?",
              "It itches a little. One side looks uneven."),
             ("Have you had many sunburns, or does skin cancer run in your family?",
              "Several sunburns when I was young. Nobody in my family."),
             (_Q_MEDS, "No medication. No allergies.")),
        puntos=("Mole on the back that grew and darkened over three months, mild itch, uneven border.",
                "Several sunburns in youth; no family history of skin cancer.",
                "No bleeding or ulceration."),
        dif=(("mg-lesion-pigmentada", 0.6), ("mg-nevo", 0.4)),
        sug=(),
        examen="Left upper back: pigmented lesion 8 mm, asymmetric, irregular border, two shades of brown, flat. "
               "No ulceration. No enlarged axillary nodes. Other moles regular.",
        dx=("mg-lesion-pigmentada",), est=("Dermoscopy and excision biopsy",), der=("Dermatology (priority)",),
        med=(),
        notas="Dermatology appointment this week; do not scratch or treat the mole. "
              "Sunscreen SPF 50 on exposed skin."),
    # 16 — red eye
    dict(
        mas=(("Is your vision blurred, and does the eye hurt or does light bother you?",
              "I see fine. It feels like sand, no real pain."),
             ("What is the discharge like?", "Yellowish. My eyelids were stuck this morning."),
             ("Do you wear contact lenses?", "No.")),
        puntos=("Red, itchy left eye since yesterday with yellowish discharge, eyelids stuck in the morning.",
                "Vision unchanged, no pain or light sensitivity.",
                "Does not wear contact lenses."),
        dif=(("mg-conjuntivitis", 0.85), ("mg-rinitis-alergica", 0.15)),
        sug=(),
        examen="Visual acuity equal in both eyes. Left conjunctiva diffusely red with mucopurulent discharge, "
               "clear cornea, round reactive pupil. Right eye normal.",
        dx=("mg-conjuntivitis",), est=(), der=(),
        med=(("Tobramycin eye drops 0.3 %", "1 drop in the left eye", "every 6 h", "7 days"),),
        notas="Wash hands often, own towel and pillowcase. Come back at once with pain, "
              "blurred vision or if light starts to hurt."),
    # 17 — vomiting and diarrhea
    dict(
        mas=(("How many times, and is there blood or fever?",
              "I vomited three times and went to the toilet about six. No blood. 37.6 at most."),
             ("Are you passing urine, and can you drink?", "Yes, I drink in small sips and I pass urine."),
             ("Did anyone else who ate with you get sick?", "My partner, after the same dinner.")),
        puntos=("Vomiting three times and six loose stools since last night, low-grade fever.",
                "Keeps fluids down and passes urine; no blood in stool.",
                "Partner sick after the same dinner."),
        dif=(("mg-gastroenteritis", 0.9), ("mg-dolor-abdominal", 0.1)),
        sug=(),
        examen="Temp 37.3 °C, BP 114/72, HR 90. Moist tongue, normal skin turgor. Soft abdomen, "
               "diffusely tender without guarding, active bowel sounds.",
        dx=("mg-gastroenteritis",), est=(), der=(),
        med=(("Oral rehydration salts", "1 sachet in 1 litre of water", "as needed", "2 days"),
             ("Paracetamol", "500 mg", "every 8 h", "2 days")),
        notas="Small sips often; rice, banana and toast as you get hungry. Go to the emergency room "
              "with blood in the stool, no urine in eight hours or fever above 38.5."),
    # 18 — wrist pain
    dict(
        mas=(("Which fingers tingle?", "The thumb, index and middle finger. I shake my hand and it eases."),
             ("Do you drop things or feel the hand weak?", "Not really. Sometimes buttons are harder."),
             ("How many hours a day do you type?", "Eight or nine, with a laptop.")),
        puntos=("Right wrist pain when typing for a month; thumb, index and middle finger tingle at night.",
                "Shaking the hand relieves it; mild clumsiness with buttons.",
                "Types eight to nine hours a day on a laptop."),
        dif=(("mg-tunel-carpiano", 0.75), ("mg-tendinitis-muneca", 0.25)),
        sug=(),
        examen="Right hand: Phalen positive at 30 seconds, Tinel positive over the carpal tunnel. "
               "Thumb strength preserved, no thenar wasting, sensation slightly reduced on the index tip.",
        dx=("mg-tunel-carpiano",), est=("Nerve conduction study of the right median nerve",), der=("kinesiologia",),
        med=(("Ibuprofen", "400 mg", "every 8 h", "5 days"),),
        notas="Wrist splint in neutral position at night for six weeks. External keyboard and mouse, "
              "forearms supported, a short break every hour."),
    # 19 — blocked nose and facial pressure
    dict(
        mas=(("What colour is the mucus, and do you have fever or tooth pain?",
              "Thick and green. No fever. My upper teeth ache when I bend down."),
             ("Was it getting better and then worse again?", "Yes, the cold was almost gone and then this."),
             (_Q_MEDS, "A decongestant spray for five days. No allergies.")),
        puntos=("Blocked nose with thick green discharge and facial pressure for ten days after a cold.",
                "Got worse after improving; upper teeth ache on bending forward; no fever.",
                "Used a decongestant spray for five days."),
        dif=(("mg-sinusitis", 0.7), ("mg-iras", 0.2), ("mg-rinitis-alergica", 0.1)),
        sug=(),
        examen="Temp 36.9 °C. Tender over both maxillary sinuses, purulent discharge in the middle meatus, "
               "postnasal drip. Ears and lungs normal.",
        dx=("mg-sinusitis",), est=(), der=(),
        med=(("Amoxicillin", "500 mg", "every 8 h", "7 days"),
             ("Budesonide nasal spray", "2 sprays in each nostril", "every 12 h", "14 days")),
        notas="Stop the decongestant spray. Saline rinses three times a day. "
              "Come back with swelling around an eye, high fever or no change in five days."),
    # 20 — recurrent migraines
    dict(
        mas=(("How long does an attack last, and what do you take?",
              "A whole day. Ibuprofen 600 mg; it used to stop it in two hours."),
             ("Have the attacks changed, or do you get warning signs?",
              "Same pain, left side, with nausea. Zigzag lights for twenty minutes before."),
             ("Anything new — sleep, stress, hormones, coffee?", "I sleep five hours since I changed shifts.")),
        puntos=("Three migraine attacks this month, each a full day; ibuprofen 600 mg helps less than before.",
                "Usual pattern: left-sided, nausea, visual aura for twenty minutes. No new features.",
                "Sleeping five hours since a change of shifts."),
        dif=(("mg-migrana", 0.9), ("mg-cefalea-tensional", 0.1)),
        sug=(),
        examen="BP 122/78, HR 72. Normal neurological examination: cranial nerves, fundi, strength, "
               "coordination and gait.",
        dx=("mg-migrana",), est=(), der=(),
        med=(("Sumatriptan", "50 mg", "as needed", "at the start of an attack, at most 2 a day"),
             ("Propranolol", "40 mg", "every 12 h", "90 days")),
        notas="Headache diary: date, trigger, what you took. Seven hours of sleep. "
              "Control in six weeks to adjust the preventive dose."),
    # 21 — nosebleeds
    dict(
        mas=(("From one side or both, and how long do they last?",
              "Always the right side. Five minutes with pressure."),
             ("Any bruises, bleeding gums or blood thinners?", "No bruises. I take no medication."),
             ("Do you blow or pick your nose often?", "I blow it a lot; the heating dries it.")),
        puntos=("Two nosebleeds this week from the right nostril, five minutes each, stop with pressure.",
                "No bruising or gum bleeding; no blood thinners.",
                "Dry indoor heating, blows the nose often."),
        dif=(("mg-epistaxis", 0.9), ("mg-hta", 0.1)),
        sug=("hemograma",),
        examen="BP 124/80. Right anterior septum dry with a small crusted vessel, no active bleeding. "
               "Throat clear, no bruises or petechiae.",
        dx=("mg-epistaxis",), est=(), der=(),
        med=(("Saline nasal gel", "inside each nostril", "every 8 h", "14 days"),),
        notas="Do not pick or blow hard. When it bleeds: lean forward and pinch the soft part of the nose "
              "for ten minutes. A bowl of water near the heater. Come back if it lasts more than 20 minutes."),
    # 22 — constipation
    dict(
        mas=(("How often do you go, and is it painful or with blood?",
              "Every four days, hard, with effort. No blood, no pain."),
             ("Any weight loss, or a change in the shape of the stool?", "No."),
             ("What do you eat and drink in a day, and any new medication?",
              "Little fruit or vegetables, three glasses of water. No new medication.")),
        puntos=("Hard stools every four days for two weeks, with straining.",
                "No blood, pain, weight loss or change in stool shape.",
                "Low-fibre diet, three glasses of water a day; no new medication."),
        dif=(("mg-constipacion", 0.85), ("mg-colon-irritable", 0.1), ("mg-hipotiroidismo", 0.05)),
        sug=(),
        examen="BP 120/76, weight stable. Soft abdomen, mild fullness in the left lower quadrant, "
               "no masses, normal bowel sounds.",
        dx=("mg-constipacion",), est=(), der=("nutricion",),
        med=(("Psyllium husk", "1 sachet (3.4 g) in a glass of water", "every 24 h", "30 days"),),
        notas="Two litres of water, fruit with the skin and vegetables at both meals, a 30-minute walk a day. "
              "Come back with blood, weight loss or no change in three weeks."),
    # 23 — shoulder pain
    dict(
        mas=(("Which movements hurt, and does it wake you at night?",
              "Raising the arm above the shoulder and reaching behind. Yes, when I lie on it."),
             ("Did you fall, or does the arm feel weak?", "No fall. It is not weak, it just hurts."),
             (_Q_MEDS, "Paracetamol sometimes. No allergies.")),
        puntos=("Right shoulder pain for three weeks after painting a ceiling, on raising the arm and at night.",
                "No fall, no weakness.",
                "Takes paracetamol occasionally."),
        dif=(("mg-manguito", 0.75), ("mg-bursitis", 0.25)),
        sug=(),
        examen="Right shoulder: painful arc between 70° and 120°, Neer and Hawkins positive, "
               "full passive range, strength 5/5 against resistance. Neck movements painless.",
        dx=("mg-manguito",), est=("Ultrasound of the right shoulder",), der=("kinesiologia",),
        med=(("Naproxen", "500 mg", "every 12 h", "7 days"),
             ("Omeprazole", "20 mg", "every 24 h (morning)", "7 days")),
        notas="No work above the shoulder for three weeks; pendulum exercises twice a day. "
              "Ultrasound only if there is no progress after four weeks of physiotherapy."),
    # 24 — hand eczema
    dict(
        mas=((_Q_ANTES, "Every winter for years. A steroid cream clears it."),
             ("Any oozing, pus or fever?", "No. Dry skin and two small cracks on the fingers."),
             ("Do your hands get wet often?", "Yes, I wash dishes without gloves.")),
        puntos=("Hand eczema flare for a week with itching and two cracks; the usual steroid cream ran out.",
                "No oozing, pus or fever.",
                "Frequent wet work without gloves."),
        dif=(("mg-eccema", 0.85), ("mg-dermatitis-contacto", 0.15)),
        sug=(),
        examen="Dry, red, scaly skin on the back of both hands and between the fingers, "
               "two shallow fissures on the right index finger. No crusts or pus.",
        dx=("mg-eccema",), est=(), der=(),
        med=(("Betamethasone cream 0.05 %", "thin layer on the hands", "every 12 h", "10 days"),
             ("Emollient cream with urea 5 %", "after each hand wash", "as needed", "90 days")),
        notas="Cotton-lined gloves for wet work, lukewarm water, soap-free cleanser. "
              "Stop the steroid when the skin clears and keep the emollient."),
    # 25 — tick bite
    dict(
        mas=(("How long was the tick attached, and did you remove it whole?",
              "Less than a day, I think. I pulled it out with tweezers, whole."),
             ("Any fever, headache, body aches or a rash since?", "No, nothing."),
             ("Where were you when it bit you?", "Walking in tall grass by the lagoon.")),
        puntos=("Tick removed whole from the leg yesterday, attached for less than a day.",
                "No fever, headache, body aches or rash.",
                "Bitten walking in tall grass."),
        dif=(("mg-picadura", 0.95), ("mg-dermatitis-contacto", 0.05)),
        sug=(),
        examen="Afebrile. Right calf: red papule 5 mm with a central point, no spreading redness, "
               "no remaining mouthparts. No rash elsewhere, no enlarged groin nodes.",
        dx=("mg-picadura",), est=(), der=(),
        med=(("Povidone-iodine 10% solution", "a few drops on the bite", "every 12 h", "3 days"),),
        notas="Wash with soap and water; no antibiotic needed. Watch for three weeks: come back with fever, "
              "a spreading red patch or a rash."),
    # 26 — palpitations
    dict(
        mas=(("How long does an episode last, and what does it feel like?",
              "A few seconds, like a skipped beat and then a strong one."),
             ("Any chest pain, fainting or shortness of breath? Heart disease in the family?",
              "No. Nobody in my family."),
             ("How much coffee or energy drinks, and how is your sleep?",
              "Four coffees a day and an energy drink. I sleep six hours.")),
        puntos=("Brief palpitations — a skipped beat, then a strong one — several times this week, after coffee.",
                "No chest pain, fainting or breathlessness; no family heart disease.",
                "Four coffees and an energy drink a day, six hours of sleep."),
        dif=(("mg-palpitaciones", 0.6), ("mg-ansiedad", 0.25), ("mg-hipertiroidismo", 0.15)),
        sug=("ecg", "hemograma"),
        examen="BP 122/76, HR 78 regular with two early beats in a minute. No murmurs. "
               "Thyroid not enlarged, no tremor. ECG: sinus rhythm, isolated ventricular ectopic beats, normal QT.",
        dx=("mg-palpitaciones",), est=("ecg", "hemograma", "TSH and potassium"), der=(),
        med=(),
        notas="At most one coffee a day, no energy drinks, seven hours of sleep. "
              "Go to the emergency room with chest pain, fainting or palpitations lasting more than a few minutes."),
    # 27 — heel pain
    dict(
        mas=(("Does it ease as you walk, and does it come back?",
              "After a few minutes it eases. It returns after sitting for long."),
             ("Did you change shoes or training lately?", "New flat shoes and longer runs for two months."),
             (_Q_MEDS, "Nothing. No allergies.")),
        puntos=("Left heel pain for a month with the first steps of the morning and after sitting.",
                "Eases after a few minutes of walking.",
                "New flat shoes and longer runs for two months."),
        dif=(("mg-fascitis", 0.85), ("mg-tendinopatia-aquiles", 0.15)),
        sug=(),
        examen="Left foot: tender at the inner front edge of the heel bone, pain on stretching the toes upward. "
               "Achilles tendon painless, no swelling, normal gait.",
        dx=("mg-fascitis",), est=(), der=("kinesiologia",),
        med=(("Ibuprofen", "400 mg", "every 8 h", "5 days"),),
        notas="Calf and sole stretches three times a day, roll the sole over a cold bottle for ten minutes. "
              "Cushioned shoes with heel support; half the running distance for four weeks."),
)

# The showcase patients: the model analyses their questionnaires, and the
# differential and the suggested studies shown beside its brief are these — a
# model that returned none left the screen without them.
VITRINA = {
    "99000001": dict(dif=(("mg-dbt2", 0.6), ("mg-hta", 0.4)), sug=("glucemia", "orina"),
                     med=(("Metformin", "500 mg", "Every 12 hours with meals", "3 months"),)),
    "99000002": dict(dif=(("mg-sca", 0.6), ("mg-angina-inestable", 0.25), ("mg-dolor-toracico", 0.15)),
                     sug=("ecg", "lab-troponina", "rx-torax"),
                     med=(("Aspirin", "300 mg, chewed", "Single dose now", "1 dose"),
                          ("Nitroglycerin sublingual", "0.4 mg", "Every 5 minutes while pain persists",
                           "Up to 3 doses"))),
    "99000003": dict(dif=(("mg-apendicitis", 0.7), ("mg-dolor-abdominal", 0.2), ("mg-gastroenteritis", 0.1)),
                     sug=("hemograma", "eco-abdominal", "orina"),
                     med=(("Paracetamol IV", "1 g", "Every 8 hours", "Until surgical assessment"),)),
    "99000004": dict(dif=(("mg-bronquitis", 0.5), ("mg-asma", 0.35), ("mg-neumonia", 0.15)),
                     sug=("rx-torax",),
                     med=(("Salbutamol inhaler", "100 mcg, 2 puffs", "Every 6 hours", "7 days"),)),
    "99000005": dict(dif=(("mg-gonartrosis", 0.8), ("mg-bursitis", 0.2)), sug=(),
                     med=(("Paracetamol", "1 g", "Every 8 hours", "10 days"),
                          ("Diclofenac gel 1%", "Thin layer on the knee", "Every 8 hours", "14 days"))),
    "99000006": dict(dif=(("mg-hipotiroidismo", 1.0),), sug=("hemograma", "glucemia"),
                     med=(("Levothyroxine", "75 mcg", "Once a day, fasting", "6 weeks, then TSH"),)),
}


# Who each case can be, by position: (youngest, oldest) in whole years. The
# wording, the examination and the doses of a case were written for that band
# (the product owner, 2026-11-30: a 28-year-old weighing 24 kg). A case not
# listed is any adult from 16.
_ADULTO = (16, 85)
EDADES = {
    0: (3, 85), 6: (3, 85), 8: (3, 85), 9: (6, 85), 16: (3, 85), 17: (3, 85), 25: (3, 85),
    1: (20, 70), 2: (40, 85), 5: (16, 50), 10: (16, 60), 11: (18, 85), 12: (18, 75),
    13: (55, 85), 14: (25, 85), 15: (25, 85), 18: (30, 70), 20: (18, 55), 22: (30, 85),
    23: (35, 80), 24: (18, 70), 26: (18, 85), 27: (25, 75),
}
SOLO = {12: "F"}
_NINO_HASTA = 12  # doses by weight and a child's vital signs up to this age

# A child's dose of the drugs the child-fit cases prescribe; the rest of those
# cases' drugs are topical and read the same at any age.
_DOSIS_NINO = {
    "Paracetamol": "15 mg/kg per dose (oral suspension)",
    "Ibuprofen": "10 mg/kg per dose (oral suspension)",
    "Loratadine": "5 mg (syrup)",
    "Budesonide nasal spray": "1 spray in each nostril (64 mcg each)",
}
# The examination of a child, where the adult one quotes adult vital signs.
_EXAMEN_NINO = {
    0: "Temp 37.6 \u00b0C, HR 98, well hydrated. Red pharynx without exudate, tonsils not enlarged, "
       "small tender neck nodes. Clear lungs.",
    17: "Temp 37.4 \u00b0C, HR 102, capillary refill under 2 seconds. Moist tongue, tears present. "
        "Soft abdomen, no guarding, active bowel sounds.",
}


def fits(n, edad, sexo=None):
    """Whether day case `n` can be this person. An unknown age is an adult's."""
    lo, hi = EDADES.get(n, _ADULTO)
    if SOLO.get(n) and sexo and sexo != SOLO[n]:
        return False
    return lo <= (40 if edad is None else edad) <= hi


def case_for(n0, edad, sexo=None, usados=()):
    """The first case from `n0` on that fits the person and nobody of the same
    list has; a used one that fits when every fitting one is taken."""
    orden = [(n0 + k) % len(CASOS) for k in range(len(CASOS))]
    aptos = [n for n in orden if fits(n, edad, sexo)]
    libres = [n for n in aptos if n not in usados]
    return (libres or aptos or orden)[0]


def for_age(n, edad):
    """Day case `n` as written for a person of `edad`: a child's doses and
    vital signs up to 12, the case itself otherwise."""
    caso = CASOS[n]
    if edad is None or edad > _NINO_HASTA:
        return caso
    return dict(caso, examen=_EXAMEN_NINO.get(n, caso["examen"]),
                med=tuple((nombre, _DOSIS_NINO.get(nombre, dosis), frec, dur)
                          for nombre, dosis, frec, dur in caso["med"]))


def transcript(pregunta, relato, caso):
    """The whole questionnaire of a day case, as (role, text) pairs."""
    out = [("assistant", pregunta), ("user", relato)]
    for q, a in caso["mas"]:
        out += [("assistant", q), ("user", a)]
    return out


def brief(caso):
    return [{"priority": n, "point": p} for n, p in enumerate(caso["puntos"], 1)]


def differential(caso):
    """The differential of a case. The suggested medication rides on its first
    entry (`medicacion`): the consultation offers it as rows to tick, and the
    interview keeps one suggestion column instead of a new one."""
    out = [{"id": i, "prob": p} for i, p in caso["dif"]]
    if out and caso.get("med"):
        out[0]["medicacion"] = [{"nombre": n, "dosis": d, "frecuencia": f, "duracion": t}
                                for n, d, f, t in caso["med"]]
    return out


def _de_catalogo(ids_o_textos, catalogo):
    """Catalog ids → the catalog's own entry; anything else is the doctor's
    own wording (`custom`), the two shapes the consultation saves."""
    por_id = {c.get("id"): c for c in catalogo}
    out = []
    for x in ids_o_textos:
        c = por_id.get(x)
        out.append({"id": c["id"], "label": c.get("label") or "", "custom": False} if c
                   else {"id": None, "label": x, "custom": True})
    return out


def visit(caso, diagnosticos, estudios, derivaciones):
    """What the doctor confirmed for a seen patient, in the shapes
    `consult_admin.confirm_payload` saves. The three arguments are the
    doctor's own catalogs (`intake_catalog`), already in the wording this
    installation stores."""
    por_id = {d.get("id"): d for d in diagnosticos}
    dx = []
    for i in caso["dx"]:
        d = por_id.get(i)
        if d:
            dx.append({"id": d["id"], "label": d.get("label") or "", "codigo": d.get("codigo"),
                       "sistema": d.get("sistema") or "CIE-10", "custom": False})
    return {
        "diagnosticos": dx,
        "estudios": _de_catalogo(caso["est"], estudios),
        "derivaciones": _de_catalogo(caso["der"], derivaciones),
        "medicacion": [{"nombre": n, "dosis": d, "frecuencia": f, "duracion": t, "custom": True}
                       for n, d, f, t in caso["med"]],
        "notas": caso["notas"],
        "examen": caso["examen"],
    }
