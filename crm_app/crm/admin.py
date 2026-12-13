from django.contrib import admin

from . import models

# регистрируем таблицы в админке
for m in (models.Sotr, models.Istoch, models.Prais, models.Client, models.Zayav,
          models.Sdelka,models.Project, models.Task):
    admin.site.register(m)