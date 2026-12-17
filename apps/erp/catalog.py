import re
from decimal import Decimal

from django.forms.models import ModelChoiceField, ModelChoiceIterator


_LITRES = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:litros?|ltrs?|lts?|ls?)\b")
_GEL = re.compile(r"\b(?:(?:thermo|termo|refri)[\s-]*)?gel(?:es)?(?=\W|\d|$)")
_WEIGHT = re.compile(r"(\d+(?:[.,]\d+)?)\s*(kg|kgs|kilos?|kilogramos?|g|grs?|gramos?)\b")
_SIZE = re.compile(r"(?<!\w)(\d+(?:[.,]\d+)?)\b")


def product_key(item):
    name = (item.product_name if hasattr(item, "product_name") else item.name).casefold()
    gel = _GEL.search(name)
    litres = _LITRES.search(name)
    if gel:
        weight = _WEIGHT.search(name)
        # Prefer explicit units. Ignore catalogue prefixes such as DEMO-TP26.
        size = weight or _SIZE.search(name[gel.end():]) or _SIZE.search(name[:gel.start()])
        amount = Decimal(size[1].replace(",", ".")) if size else Decimal("Infinity")
        if weight and weight[2].startswith("k"):
            amount *= 1000
        return 1, amount, name, item.pk
    if litres:
        return 0, Decimal(litres[1].replace(",", ".")), name, item.pk
    return 2, Decimal("Infinity"), name, item.pk


class ProductIterator(ModelChoiceIterator):
    def __iter__(self):
        if self.field.empty_label is not None:
            yield "", self.field.empty_label
        for obj in sorted(self.queryset, key=product_key):
            yield self.choice(obj)


class ProductChoice(ModelChoiceField):
    iterator = ProductIterator
