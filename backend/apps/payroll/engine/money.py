"""Arithmétique monétaire : Decimal uniquement (jamais float), arrondi explicite et configurable."""
from decimal import ROUND_DOWN, ROUND_HALF_EVEN, ROUND_HALF_UP, ROUND_UP, Decimal, localcontext

ZERO = Decimal("0")
# Précision de STOCKAGE des montants (colonnes DECIMAL(18,4)) : même en arrondi « sur le total »,
# une ligne ne porte jamais plus de 4 décimales, pour que ce qui est affiché = ce qui est stocké.
STORAGE_DP = 4

_MODES = {
    "half_up": ROUND_HALF_UP,
    "half_even": ROUND_HALF_EVEN,
    "down": ROUND_DOWN,
    "up": ROUND_UP,  # loin de zéro (symétrique de « down », qui tronque vers zéro)
}
ROUNDING_MODES = tuple(_MODES)
ROUNDING_SCOPES = ("line", "total")


def D(value) -> Decimal:
    """Convertit en Decimal en REFUSANT float (une valeur binaire approchée n'a rien à faire dans la paie)."""
    if isinstance(value, float):
        raise TypeError("float interdit pour un montant : utiliser Decimal ou str")
    if isinstance(value, bool):
        raise TypeError("bool n'est pas un montant")
    return value if isinstance(value, Decimal) else Decimal(str(value))


class Rounder:
    def __init__(self, mode: str, decimals: int):
        if mode not in _MODES:
            raise ValueError(f"mode d'arrondi inconnu : {mode}")
        if not 0 <= decimals <= STORAGE_DP:
            raise ValueError(f"nombre de décimales hors [0, {STORAGE_DP}] : {decimals}")
        self.mode, self.decimals = mode, decimals

    def _q(self, value: Decimal, dp: int) -> Decimal:
        with localcontext() as ctx:
            ctx.prec = 40
            return value.quantize(Decimal(1).scaleb(-dp), rounding=_MODES[self.mode])

    def currency(self, value: Decimal) -> Decimal:
        """Arrondi à la précision de la devise."""
        return self._q(value, self.decimals)

    def storage(self, value: Decimal) -> Decimal:
        """Arrondi à la précision de stockage (4 décimales)."""
        return self._q(value, STORAGE_DP)
