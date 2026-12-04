from rest_framework.pagination import PageNumberPagination


class StandardPagination(PageNumberPagination):
    """Pagination par page pour les tables d'administration (?page=, ?page_size=, max 100)."""

    page_size = 25
    page_size_query_param = "page_size"
    max_page_size = 100
