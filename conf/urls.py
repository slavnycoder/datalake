from django.contrib import admin
from django.urls import path

# The admin is the UI. Case managers need a case view, not a DAG view.
urlpatterns = [path("", admin.site.urls)]
