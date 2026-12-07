from django.contrib.auth import views as auth_views
from django.urls import path
from . import views

urlpatterns = [
    path("register/", views.register, name="register"),
    path("register/<str:kind>/", views.register, name="register_kind"),
    path("login/", views.login_choice, name="login"),
    path("login/restaurant/", views.RestaurantLoginView.as_view(), name="restaurant_login"),
    path("login/ngo/", views.NGOLoginView.as_view(), name="ngo_login"),
    path("logout/", auth_views.LogoutView.as_view(next_page="landing"), name="logout"),
    path("workspace/setup/", views.organization_setup, name="organization_setup"),
]
