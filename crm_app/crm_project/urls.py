from django.contrib import admin
from django.contrib.auth import views as av
from django.urls import path

from crm import views as v

urlpatterns = [
    path("admin/", admin.site.urls),
    path("vhod/", av.LoginView.as_view(template_name="vhod.html"), name="vhod"),
    path("vyhod/", av.LogoutView.as_view(), name="vyhod"),
    path("", v.glav, name="glav"),

    path("zayavki/", v.zlist, name="zlist"),
    path("zayavki/nov/", v.znov, name="znov"),
    path("zayavki/<int:pk>/", v.zkart, name="zkart"),

    path("klienty/", v.klist, name="klist"),
    path("klienty/nov/", v.knov, name="knov"),
    path("klienty/<int:pk>/", v.kkart, name="kkart"),
    path("klienty/<int:pk>/izm/", v.kizm, name="kizm"),

    path("sdelki/", v.slist, name="slist"),
    path("sdelki/<int:pk>/", v.skart, name="skart"),
    path("sdelki/<int:pk>/izm/", v.sizm, name="sizm"),
    path("sdelki/<int:pk>/dalee/", v.sdal, name="sdal"),
    path("sdelki/<int:pk>/otkaz/", v.sotk, name="sotk"),
    path("sdelki/<int:pk>/dobav/", v.sdob, name="sdob"),
    path("sdelki/<int:pk>/udal/<int:ps>/", v.sudal, name="sudal"),

    path("proekty/", v.plist, name="plist"),
    path("proekty/nov/", v.pnov, name="pnov"),
    path("proekty/<int:pk>/", v.pkart, name="pkart"),
    path("proekty/<int:pk>/izm/", v.pizm, name="pizm"),
    path("proekty/<int:pk>/zad/", v.pzad, name="pzad"),
    path("proekty/<int:pk>/gotov/<int:pz>/", v.pgot, name="pgot"),

    path("istoch/", v.ilist, name="ilist"),
    path("istoch/nov/", v.inov, name="inov"),
    path("istoch/<int:pk>/izm/", v.iizm, name="iizm"),
    path("dash/", v.dash, name="dash"),
]
