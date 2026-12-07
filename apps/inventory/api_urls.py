from rest_framework.routers import DefaultRouter
from .api_views import FoodCategoryViewSet, InventoryItemViewSet

router = DefaultRouter()
router.register("inventory", InventoryItemViewSet, basename="api-inventory")
router.register("categories", FoodCategoryViewSet, basename="api-categories")

urlpatterns = router.urls
