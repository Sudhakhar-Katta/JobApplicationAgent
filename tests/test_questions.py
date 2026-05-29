from backend.questions import match_answer, normalize_question


def test_normalize_question_removes_company_name_and_noise():
    assert normalize_question("Why do you want to work at Acme Robotics?", "Acme Robotics") == "why do you want to work at"


def test_match_answer_exact_after_normalization():
    answers = {"Why do you want to work here?": "I like the product and role fit."}

    assert match_answer("Why do you want to work here?", answers) == (
        "why do you want to work here",
        "I like the product and role fit.",
    )


def test_match_answer_uses_company_agnostic_fuzzy_match():
    answers = {"Why are you interested in Acme Robotics?": "The robotics mission fits my experience."}

    assert match_answer("Why are you interested in this company?", answers, company="Acme Robotics", threshold=0.55) == (
        "why are you interested in",
        "The robotics mission fits my experience.",
    )


def test_match_answer_rejects_low_similarity():
    answers = {"What is your earliest start date?": "June 2027"}

    assert match_answer("Describe a challenging technical project.", answers) is None
