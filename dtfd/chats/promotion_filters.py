import re


PROMOTION_TERM = r'\b(?:promocao|promocoes|ofertas?|descontos?|promos?)\b'


def promotion_request(text):
    """Recebe texto sem acentos. None remove o requisito; False exclui ofertas."""
    match = re.search(PROMOTION_TERM, text)
    if not match:
        return False, None
    prefix = text[max(0, match.start() - 60):match.start()]
    if re.search(r'(?:nao (?:precisa|preciso)(?: ser| ter| de| estar| em)*|sem filtros?(?: de)?|retir\w*|remov\w*|ignor\w*|tanto faz(?: ter)?|com ou sem)\s*(?:a |as |o |os |filtro de )?$', prefix):
        return True, None
    if re.search(r'(?:sem|nao quero|nao tenha)\s*$', prefix):
        return True, False
    return True, True
