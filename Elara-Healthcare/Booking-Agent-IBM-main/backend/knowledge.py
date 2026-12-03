"""
Predefined medical knowledge base + retrieval.

Everything the assistants say about diseases and medicines comes from these
tables via plain database lookups - the language model only decides *which*
lookup to run. It never writes medical content itself.

The seed data below is generic reference material for a demo. It carries no
dosages on purpose (dosage is always the prescribing doctor's decision and
lives on the Prescription row), and it must be reviewed and replaced by the
clinic's own clinician-approved content before real-world use.
"""

import re
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models import Disease, DiseaseMedicine, Doctor, Medicine

# ---------------------------------------------------------------------------
# Seed data
# ---------------------------------------------------------------------------
_MEDICINES = [
    ("Paracetamol", "Analgesic / antipyretic", "Used for fever and mild pain. Dose and interval are set by your doctor - do not exceed the prescribed daily limit.", False),
    ("Ibuprofen", "NSAID", "Pain and fever relief, usually taken after food. Not suitable for everyone (for example stomach ulcers, kidney disease or suspected dengue) - only on a doctor's advice.", False),
    ("Cetirizine", "Antihistamine", "For allergy symptoms such as sneezing and itching. May cause drowsiness.", False),
    ("Fluticasone nasal spray", "Corticosteroid nasal spray", "Used regularly, as directed, to control allergic nasal symptoms.", True),
    ("Oseltamivir", "Antiviral", "Prescription antiviral for influenza; works best when started early. Complete the full course.", True),
    ("Oral Rehydration Salts (ORS)", "Rehydration", "Replaces fluids and salts lost through diarrhoea or vomiting. Mix with the amount of clean water stated on the pack.", False),
    ("Ondansetron", "Antiemetic", "Prescription medicine for nausea and vomiting.", True),
    ("Sumatriptan", "Triptan", "Prescription migraine medicine, taken at the start of an attack as directed.", True),
    ("Nitrofurantoin", "Antibiotic", "Prescription antibiotic for uncomplicated urinary infections. Usually taken with food; finish the full course.", True),
    ("Amlodipine", "Calcium channel blocker", "Prescription blood pressure medicine, usually taken once a day at the same time each day.", True),
    ("Losartan", "Angiotensin receptor blocker", "Prescription blood pressure medicine. Not to be used in pregnancy.", True),
    ("Metformin", "Biguanide", "Prescription medicine that helps control blood sugar in type 2 diabetes, usually taken with meals.", True),
    ("Salbutamol inhaler", "Bronchodilator (reliever)", "Quick-relief inhaler for wheezing and breathlessness in asthma. Ask for a demonstration of the inhaler technique.", True),
    ("Budesonide inhaler", "Inhaled corticosteroid (controller)", "Used regularly to prevent asthma attacks. Rinse your mouth after each use.", True),
    ("Pantoprazole", "Proton pump inhibitor", "Reduces stomach acid; usually taken before breakfast on an empty stomach.", True),
    ("Antacid (aluminium/magnesium hydroxide)", "Antacid", "Quick relief for heartburn; take as directed on the label.", False),
    ("Azithromycin", "Antibiotic", "Prescription antibiotic. Complete the full course exactly as directed.", True),
    ("Artificial tears", "Lubricating eye drops", "Soothes dry or irritated eyes; can be used as needed.", False),
    ("Moxifloxacin eye drops", "Antibiotic eye drops", "Prescription eye drops for bacterial conjunctivitis. Wash your hands before and after use.", True),
]

# (name, symptoms, description, is_emergency, specialty, care_note, [medicines])
_DISEASES = [
    (
        "Common Cold",
        "runny nose, sneezing, sore throat, cough, nasal congestion, mild fever, tiredness",
        "A mild viral infection of the nose and throat that usually clears on its own within about a week.",
        False, "General Physician",
        "Rest and fluids help. See a doctor if symptoms last more than 10 days or get worse.",
        ["Paracetamol", "Cetirizine"],
    ),
    (
        "Influenza (Flu)",
        "fever, body ache, chills, dry cough, tiredness, headache, sore throat",
        "A viral respiratory infection that comes on suddenly with fever and body aches and is usually more severe than a cold.",
        False, "General Physician",
        "Rest, fluids and early medical review are advised, especially for older adults, children and people with chronic illness.",
        ["Paracetamol", "Oseltamivir"],
    ),
    (
        "Migraine",
        "severe headache, throbbing headache, nausea, vomiting, sensitivity to light, sensitivity to sound, visual aura",
        "A recurring headache disorder, often one-sided and throbbing, that can come with nausea and sensitivity to light and sound.",
        False, "General Physician",
        "Keeping a trigger diary helps. A sudden 'worst ever' headache is different and needs urgent care.",
        ["Paracetamol", "Ibuprofen", "Sumatriptan"],
    ),
    (
        "Gastroenteritis",
        "diarrhea, vomiting, nausea, stomach cramps, fever, dehydration",
        "Inflammation of the stomach and intestines, usually from a viral or bacterial infection, causing diarrhoea and vomiting.",
        False, "General Physician",
        "Staying hydrated is the priority. Seek care promptly for blood in stool, persistent vomiting or signs of dehydration.",
        ["Oral Rehydration Salts (ORS)", "Ondansetron", "Paracetamol"],
    ),
    (
        "Allergic Rhinitis",
        "sneezing, runny nose, itchy eyes, watery eyes, nasal congestion, itchy throat",
        "An allergic reaction of the nose to triggers such as pollen, dust or pets, causing sneezing, itching and a runny or blocked nose.",
        False, "General Physician",
        "Identifying and avoiding triggers helps. Persistent symptoms are worth reviewing with a doctor.",
        ["Cetirizine", "Fluticasone nasal spray"],
    ),
    (
        "Urinary Tract Infection",
        "burning urination, frequent urination, urgency to urinate, lower abdominal pain, cloudy urine, blood in urine",
        "An infection of the bladder or urinary tract, more common in women, causing painful and frequent urination.",
        False, "General Physician",
        "Drink plenty of water. Fever, back pain or vomiting can mean the infection has spread and needs prompt review.",
        ["Nitrofurantoin", "Paracetamol"],
    ),
    (
        "Hypertension",
        "headache, dizziness, blurred vision, nosebleed, palpitations",
        "Persistently high blood pressure. It often has no symptoms at all and is usually found on routine measurement.",
        False, "Cardiologist",
        "Regular blood pressure checks, a low-salt diet and exercise are the foundation; medicines are chosen by the doctor.",
        ["Amlodipine", "Losartan"],
    ),
    (
        "Type 2 Diabetes",
        "increased thirst, frequent urination, tiredness, blurred vision, slow healing wounds, weight loss, increased hunger",
        "A long-term condition in which the body does not use insulin properly, leading to high blood sugar.",
        False, "General Physician",
        "Diagnosis needs blood tests. Diet, activity and regular monitoring are central to management.",
        ["Metformin"],
    ),
    (
        "Asthma",
        "wheezing, chest tightness, night cough, cough, breathlessness",
        "A long-term condition in which the airways become inflamed and narrow, causing wheezing, cough and breathlessness.",
        False, "General Physician",
        "Knowing your triggers and using your inhalers correctly is key. Struggling to breathe is an emergency.",
        ["Salbutamol inhaler", "Budesonide inhaler"],
    ),
    (
        "Acid Reflux (GERD)",
        "heartburn, acid regurgitation, bloating, upper abdominal pain, nausea, sour taste, burping",
        "Stomach acid flowing back into the food pipe, causing a burning feeling in the chest or throat after meals.",
        False, "General Physician",
        "Smaller meals, avoiding late-night eating and trigger foods help. Chest pain should always be checked urgently to rule out the heart.",
        ["Pantoprazole", "Antacid (aluminium/magnesium hydroxide)"],
    ),
    (
        "Typhoid Fever",
        "prolonged fever, abdominal pain, weakness, headache, constipation, loss of appetite",
        "A bacterial infection spread through contaminated food or water, causing a fever that steadily rises over several days.",
        False, "General Physician",
        "Needs a blood test and a full antibiotic course under a doctor's supervision.",
        ["Paracetamol", "Azithromycin"],
    ),
    (
        "Dengue Fever",
        "high fever, severe headache, pain behind the eyes, joint pain, muscle pain, rash, nausea",
        "A mosquito-borne viral infection causing sudden high fever, severe body aches and a rash.",
        False, "General Physician",
        "Platelet counts need monitoring. Avoid anti-inflammatory painkillers unless the doctor says so, and seek urgent care for bleeding or severe abdominal pain.",
        ["Paracetamol"],
    ),
    (
        "Conjunctivitis",
        "red eyes, itchy eyes, watery eyes, eye discharge, gritty feeling in eyes",
        "Inflammation of the thin layer covering the white of the eye, caused by infection or allergy. It can spread easily.",
        False, "General Physician",
        "Wash hands often and avoid sharing towels. See a doctor if there is pain, reduced vision or light sensitivity.",
        ["Artificial tears", "Moxifloxacin eye drops"],
    ),
    # Emergencies: no medicines listed on purpose - these go to a doctor, now.
    (
        "Heart Attack",
        "chest pain, chest pressure, pain spreading to left arm, jaw pain, sweating, shortness of breath, nausea",
        "A blockage of blood flow to the heart muscle. This is a medical emergency.",
        True, "Cardiologist",
        "Call emergency services immediately. Do not wait for symptoms to settle.",
        [],
    ),
    (
        "Stroke",
        "face drooping, slurred speech, sudden weakness, sudden numbness, confusion, loss of balance, sudden severe headache",
        "A sudden interruption of blood supply to part of the brain. This is a medical emergency where minutes matter.",
        True, "Neurologist",
        "Call emergency services immediately. Note the time symptoms began.",
        [],
    ),
    (
        "Anaphylaxis",
        "throat swelling, difficulty breathing, hives, swelling of lips, swelling of tongue, dizziness, wheezing",
        "A severe, rapid allergic reaction that can close the airway. This is a medical emergency.",
        True, "Emergency Medicine",
        "Call emergency services immediately.",
        [],
    ),
    (
        "Appendicitis",
        "severe abdominal pain, pain in lower right abdomen, loss of appetite, nausea, vomiting, fever",
        "Inflammation of the appendix that usually needs urgent surgical assessment.",
        True, "General Surgeon",
        "Seek urgent medical care; do not eat or drink while waiting for assessment.",
        [],
    ),
    (
        "Preeclampsia",
        "swelling of face, swelling of hands, severe headache, blurred vision, upper abdominal pain, pregnancy",
        "A pregnancy-related condition with high blood pressure that can endanger mother and baby.",
        True, "Gynecologist",
        "Any pregnancy-related concern must be reviewed by a doctor promptly.",
        [],
    ),
]

_SAMPLE_DOCTORS = [
    ("Dr. Anita Sharma", "General Physician", "0,1,2,3,4,5", 9, 17),
    ("Dr. Rahul Mehta", "Cardiologist", "0,1,2,3,4", 10, 16),
    ("Dr. Kavita Rao", "Gynecologist & Obstetrician", "0,1,2,3,4,5", 9, 15),
    ("Dr. Sameer Khan", "Pediatrician", "0,1,2,3,4,5", 10, 18),
]


async def seed_knowledge(session: AsyncSession) -> None:
    """Idempotent: only fills tables that are completely empty."""
    if (await session.execute(select(Disease.id).limit(1))).first() is None:
        medicines = {}
        for name, drug_class, instructions, rx in _MEDICINES:
            med = Medicine(name=name, drug_class=drug_class, general_instructions=instructions, requires_prescription=rx)
            session.add(med)
            medicines[name] = med
        await session.flush()

        for name, symptoms, description, emergency, specialty, care_note, med_names in _DISEASES:
            disease = Disease(
                name=name, symptoms=symptoms, description=description,
                is_emergency=emergency, specialty=specialty, care_note=care_note,
            )
            session.add(disease)
            await session.flush()
            for med_name in med_names:
                session.add(DiseaseMedicine(disease_id=disease.id, medicine_id=medicines[med_name].id))
        await session.commit()


async def seed_sample_doctors(session: AsyncSession) -> None:
    if (await session.execute(select(Doctor.id).limit(1))).first() is None:
        for name, specialty, days, start_hour, end_hour in _SAMPLE_DOCTORS:
            session.add(Doctor(name=name, specialty=specialty, available_days=days, start_hour=start_hour, end_hour=end_hour))
        await session.commit()


# ---------------------------------------------------------------------------
# Symptom matching
# ---------------------------------------------------------------------------
_STOP_WORDS = {"a", "an", "the", "my", "i", "have", "has", "had", "of", "in", "on", "and", "with", "feel", "feeling", "am", "is", "very", "really", "bad"}
# Words too vague to count as evidence on their own ("pain" matches everything).
_GENERIC_WORDS = {"pain", "ache", "severe", "mild", "high", "low", "sudden", "swelling", "increased", "frequent"}

_SYNONYMS = {
    "temperature": "fever",
    "high temperature": "fever",
    "feverish": "fever",
    "throwing up": "vomiting",
    "vomit": "vomiting",
    "puking": "vomiting",
    "loose motion": "diarrhea",
    "loose motions": "diarrhea",
    "loose stools": "diarrhea",
    "diarrhoea": "diarrhea",
    "tummy ache": "stomach cramps",
    "stomach ache": "stomach cramps",
    "stomach pain": "stomach cramps",
    "body pain": "body ache",
    "body aches": "body ache",
    "muscle ache": "muscle pain",
    "tired": "tiredness",
    "fatigue": "tiredness",
    "weakness": "weakness",
    "stuffy nose": "nasal congestion",
    "blocked nose": "nasal congestion",
    "congestion": "nasal congestion",
    "head ache": "headache",
    "shivering": "chills",
    "wheeze": "wheezing",
    "peeing a lot": "frequent urination",
    "burning pee": "burning urination",
    "burning while urinating": "burning urination",
    "painful urination": "burning urination",
    "thirsty": "increased thirst",
    "red eye": "red eyes",
    "pink eye": "red eyes",
}


def _stem(token: str) -> str:
    return token[:-1] if len(token) > 4 and token.endswith("s") else token


def _tokens(text: str) -> set[str]:
    return {_stem(t) for t in re.findall(r"[a-z]+", text.lower()) if t not in _STOP_WORDS}


def normalize_symptom(text: str) -> str:
    cleaned = " ".join(re.findall(r"[a-z]+", text.lower()))
    return _SYNONYMS.get(cleaned, cleaned)


def _phrases_match(user_phrase: str, disease_phrase: str) -> bool:
    user, disease = _tokens(user_phrase), _tokens(disease_phrase)
    if not user or not disease:
        return False
    if not (user <= disease or disease <= user):
        return False
    return bool((user & disease) - _GENERIC_WORDS)


def _disease_symptoms(disease: Disease) -> list[str]:
    return [s.strip() for s in disease.symptoms.split(",") if s.strip()]


async def match_symptoms(session: AsyncSession, symptoms: list[str], limit: int = 3) -> list[dict]:
    """Ranks diseases by how many of the given symptoms they list.
    This is a lookup against the predefined database, not a diagnosis."""
    cleaned = [normalize_symptom(s) for s in symptoms if s and s.strip()]
    cleaned = [s for s in cleaned if s]
    if not cleaned:
        return []

    diseases = (await session.execute(select(Disease))).scalars().all()
    scored = []
    for disease in diseases:
        disease_symptoms = _disease_symptoms(disease)
        matched = [ds for ds in disease_symptoms if any(_phrases_match(u, ds) for u in cleaned)]
        if not matched:
            continue
        ratio = len(matched) / len(disease_symptoms)
        scored.append((len(matched), ratio, disease, matched, disease_symptoms))

    scored.sort(key=lambda row: (row[0], row[1]), reverse=True)

    results = []
    for count, ratio, disease, matched, all_symptoms in scored[:limit]:
        results.append({
            "id": disease.id,
            "name": disease.name,
            "matched_symptoms": matched,
            "listed_symptoms": all_symptoms,
            "match_strength": "strong" if count >= 3 or ratio >= 0.5 else "partial",
            "description": disease.description,
            "is_emergency": disease.is_emergency,
            "specialty": disease.specialty,
            "care_note": disease.care_note,
        })
    return results


async def find_disease(session: AsyncSession, name: str) -> Optional[Disease]:
    wanted = (name or "").strip().lower()
    if not wanted:
        return None
    diseases = (await session.execute(select(Disease))).scalars().all()
    for disease in diseases:
        if disease.name.lower() == wanted:
            return disease
    for disease in diseases:
        if wanted in disease.name.lower() or disease.name.lower() in wanted:
            return disease
    return None


async def medicines_for_disease(session: AsyncSession, disease: Disease) -> list[dict]:
    rows = await session.execute(
        select(Medicine)
        .join(DiseaseMedicine, DiseaseMedicine.medicine_id == Medicine.id)
        .where(DiseaseMedicine.disease_id == disease.id)
        .order_by(Medicine.name)
    )
    return [
        {
            "name": m.name,
            "drug_class": m.drug_class,
            "general_instructions": m.general_instructions,
            "requires_prescription": m.requires_prescription,
        }
        for m in rows.scalars().all()
    ]
