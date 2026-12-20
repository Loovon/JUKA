from django.shortcuts import render

from .models import Category


def category_index(request):
    """Public directory of JUKA's top-level product categories."""
    categories = (Category.objects
                  .filter(parent__isnull=True)
                  .prefetch_related("children")
                  .order_by("name", "pk"))
    return render(request, "categories/index.html", {"categories": categories})
