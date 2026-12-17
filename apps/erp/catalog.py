import re
from decimal import Decimal

from django.forms.models import ModelChoiceField, ModelChoiceIterator


def product_key(item):
    name = (item.product_name if hasattr(item, "product_name") else item.name).casefold()
    gel = re.search(r"\bgel(?:es)?(?=\W|\d|$)|refrigel", name)
    litres = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:litros?|ltrs?|lts?|ls?)\b", name)
    size = re.search(r"(\d+(?:[.,]\d+)?)", name[gel.end():]) if gel else litres
    if gel and not size:
        size = re.search(r"(\d+(?:[.,]\d+)?)", name)
    return (1 if gel else 0 if litres else 2,
            Decimal(size.group(1).replace(",", ".")) if size else Decimal("Infinity"),
            name, item.pk)


class ProductIterator(ModelChoiceIterator):
    def __iter__(self):
        if self.field.empty_label is not None:
            yield "", self.field.empty_label
        for obj in sorted(self.queryset, key=product_key):
            yield self.choice(obj)


class ProductChoice(ModelChoiceField):
    iterator = ProductIterator
