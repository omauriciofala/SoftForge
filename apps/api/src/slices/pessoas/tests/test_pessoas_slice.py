from src.slices.pessoas.service import infer_person_type, normalize_digits


def test_pessoas_document_normalization_and_person_type_inference() -> None:
    assert normalize_digits("123.456.789-01") == "12345678901"
    assert normalize_digits("12.345.678/0001-99") == "12345678000199"
    assert infer_person_type("123.456.789-01") == "PF"
    assert infer_person_type("12.345.678/0001-99") == "PJ"
    assert infer_person_type("", "PJ") == "PJ"
    assert infer_person_type(None, None) == "ND"
