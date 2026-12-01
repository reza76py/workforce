"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import include, path, re_path
from rest_framework.routers import DefaultRouter

from core.views import DemandViewSet, DepartmentViewSet, EmployeeViewSet, aisles_view, assign_aisle_view, build_forecasts_view, cages_view, capture_actuals_view, forecast_history_view, forecasts_view, plan_view, staffing_view

router = DefaultRouter()
router.register('employees', EmployeeViewSet)
router.register('departments', DepartmentViewSet)
router.register('demand', DemandViewSet)

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/plan/', plan_view, name='plan'),
    path('api/cages/', cages_view, name='cages'),
    path('api/staffing/', staffing_view, name='staffing'),
    path('api/forecasts/', forecasts_view, name='forecasts'),
    re_path(r'^api/forecasts/build/?$', build_forecasts_view, name='forecasts-build'),
    re_path(r'^api/forecasts/actual/?$', capture_actuals_view, name='forecasts-actual'),
    re_path(r'^api/forecasts/history/?$', forecast_history_view, name='forecasts-history'),
    path('api/aisles/', aisles_view, name='aisles'),
    re_path(r'^api/aisles/assign/?$', assign_aisle_view, name='aisle-assign'),  # with or without trailing slash
    path('api/', include(router.urls)),
]
