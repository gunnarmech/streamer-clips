import hashlib
import hmac


def signieren(zweck: str, wert: str, geheimnis: str) -> str:
    """Erste 32 Hex-Zeichen von HMAC-SHA256 ueber "zweck:wert"."""
    roh = hmac.new(geheimnis.encode(), f"{zweck}:{wert}".encode(), hashlib.sha256)
    return roh.hexdigest()[:32]


def freigabe_url(basis: str, clip_id: str, geheimnis: str) -> str:
    sig = signieren("freigabe", clip_id, geheimnis)
    return f"{basis}/freigabe?clip={clip_id}&sig={sig}"


def heute_url(basis: str, datum: str, geheimnis: str) -> str:
    sig = signieren("heute", datum, geheimnis)
    return f"{basis}/heute?d={datum}&sig={sig}"


def ranking_url(basis: str, ranking_id: str, geheimnis: str) -> str:
    sig = signieren("ranking", ranking_id, geheimnis)
    return f"{basis}/ranking?id={ranking_id}&sig={sig}"
