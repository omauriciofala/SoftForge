import re


def digits_only(raw: str | None) -> str:
    """Extrai apenas os dígitos numéricos de uma string."""
    return re.sub(r"\D+", "", str(raw or ""))


def is_whatsapp_lid(raw: str | None) -> bool:
    """Indica se um identificador é um LID interno do WhatsApp (@lid)."""
    return "@lid" in str(raw or "").strip().lower()


def normalize_br_phone_canonical(raw: str | None) -> str | None:
    """Normaliza telefone para formato canônico numérico (com DDI 55 para números BR)."""
    if is_whatsapp_lid(raw):
        return None
    head = str(raw or "").split("@", 1)[0].split(":", 1)[0].strip()
    digits = digits_only(head)
    if len(digits) < 8:
        return None
    if len(digits) in (10, 11):
        return f"55{digits}"
    if digits.startswith("55") and len(digits) in (12, 13):
        return digits
    return digits


def br_phone_lookup_keys(raw: str | None) -> tuple[list[str], list[str]]:
    """Gera chaves exatas (com variações BR de DDI 55 e 9º dígito) e sufixos (>=8 dígitos)."""
    if is_whatsapp_lid(raw):
        return [], []
    head = str(raw or "").split("@", 1)[0].split(":", 1)[0].strip()
    digits = digits_only(head)
    if len(digits) < 8:
        return [], []

    exact: list[str] = [digits]

    def _add_br_9th_variants(num_digits: str, with_ddi: bool) -> None:
        prefix = "55" if with_ddi else ""
        if len(num_digits) == 10:
            exact.append(f"{prefix}{num_digits}")
            exact.append(f"{prefix}{num_digits[:2]}9{num_digits[2:]}")
        elif len(num_digits) == 11 and num_digits[2] == "9":
            exact.append(f"{prefix}{num_digits}")
            exact.append(f"{prefix}{num_digits[:2]}{num_digits[3:]}")
        else:
            exact.append(f"{prefix}{num_digits}")

    if len(digits) in (10, 11):
        _add_br_9th_variants(digits, with_ddi=False)
        _add_br_9th_variants(digits, with_ddi=True)
    elif digits.startswith("55") and len(digits) in (12, 13):
        local = digits[2:]
        _add_br_9th_variants(local, with_ddi=True)
        _add_br_9th_variants(local, with_ddi=False)

    exact_unique = list(dict.fromkeys(exact))
    suffix_unique = list(dict.fromkeys([digits[-10:], digits[-8:]]))
    return exact_unique, suffix_unique


def phones_are_equivalent(a: str | None, b: str | None) -> bool:
    """Compara dois telefones considerando variações BR (DDI 55 + 9º dígito)."""
    keys_a, _ = br_phone_lookup_keys(a)
    keys_b, _ = br_phone_lookup_keys(b)
    if not keys_a or not keys_b:
        return False
    return bool(set(keys_a) & set(keys_b))


def extract_contact_canonical_phone(
    phone: str | None,
    wa_identity: str | None = None,
    wa_user_id: str | None = None,
) -> str | None:
    """Extrai o telefone canônico de um contato ignorando identificadores @lid."""
    for candidate in (phone, wa_identity, wa_user_id):
        if not candidate or is_whatsapp_lid(candidate):
            continue
        canonical = normalize_br_phone_canonical(candidate)
        if canonical:
            return canonical
    return None
