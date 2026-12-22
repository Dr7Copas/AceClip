"""Keyframes em ponto flutuante, só para desenhar: com milhares deles (música que abaixa a cada
fala), as contas exatas do domínio travariam a timeline a cada movimento do cursor."""

from bisect import bisect_left, bisect_right

from app.domain.timeline import AnimatedValue, Interpolation


class DrawnCurve:
    def __init__(self, value: AnimatedValue) -> None:
        self.source = value
        self.times = [float(key.time) for key in value.keyframes]
        self._values = [float(key.value) for key in value.keyframes]
        self._holds = [key.interpolation is Interpolation.HOLD for key in value.keyframes]

    def value_at(self, time: float) -> float:
        """A mesma regra de ``AnimatedValue.value_at``."""
        right = bisect_right(self.times, time)
        if right == 0 or right == len(self.times):
            return self._values[min(right, len(self.times) - 1)]
        left = right - 1
        if self._holds[left]:
            return self._values[left]
        share = (time - self.times[left]) / (self.times[right] - self.times[left])
        return self._values[left] + (self._values[right] - self._values[left]) * share

    def between(self, start: float, end: float) -> list[float]:
        return self.times[bisect_left(self.times, start) : bisect_right(self.times, end)]


class DrawnCurves:
    """Guarda a curva de cada clipe enquanto o valor dele não muda."""

    def __init__(self) -> None:
        self._known: dict[tuple[str, str], DrawnCurve] = {}

    def get(self, clip_id: str, name: str, value: AnimatedValue) -> DrawnCurve:
        curve = self._known.get((clip_id, name))
        if curve is None or curve.source is not value:
            curve = self._known[(clip_id, name)] = DrawnCurve(value)
        return curve

    def keep(self, clip_ids: set[str]) -> None:
        self._known = {key: curve for key, curve in self._known.items() if key[0] in clip_ids}
