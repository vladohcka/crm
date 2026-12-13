from datetime import date

from django import forms
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from . import schet
from .models import (CODES, STEPS, Client, Istoch, Prais, Project, Sdelka, Sotr, Stroka, Task, Zayav,
                     phone_ok)

# права доступа по ролям
RAB = ("men", "dir") #кто работает с заявками, сделками и проектами
VSE = ("men", "dir", "mar") # кто может просто смотреть
D = ("dir", "mar") # кто видит дашборд и справочник источников


def role_of(user):
    # определяем роль пользователя  
    if not user.is_authenticated:
        return None
    if user.is_superuser:
        return "dir"
    s = Sotr.objects.filter(user=user).first()
    return s.role if s else None


def prov(zapr, *roles):
    # проверка доступа: если все хорошо, возвращает None
    if not zapr.user.is_authenticated:
        return redirect("vhod")
    if role_of(zapr.user) not in roles:
        return HttpResponseForbidden("Нет доступа к этому разделу.")
    return None


def rend(zapr, shab, dan=None):
    dan = dict(dan or {})
    role = role_of(zapr.user)
    dan["role"] = role
    dan["tab"] = zapr.resolver_match.url_name[0] 
    dan["rab"] = role in RAB
    dan["D"] = role in D
    return render(zapr, shab, dan)


def zapol(zapr, Fo, obj, title, back_url, next_url=None, ish=None, back_pk=None):
    #  показать и сохранить при POST
    form = Fo(zapr.POST or None, instance=obj, initial=ish)
    if zapr.method == "POST" and form.is_valid():
        o = form.save()
        return redirect(next_url or o)
    return rend(zapr, "forma.html", {"form": form, "title": title, "back_url": back_url, "back_pk": back_pk})


def datpol():
    # виджет календарика для полей с датой
    return forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


def glav(zapr):
    # главная страница 
    otv = prov(zapr, *VSE)
    if otv:
        return otv
    projects = [p for p in Project.objects.exclude(status="gotov").select_related("client")]
    dan = {
        "nz": Zayav.objects.filter(status="nov").count(),
        "rs": Sdelka.objects.filter(status="rab").count(),
        "pr": len(projects),
        "ot": sum(1 for p in projects if p.otkl()),   # считаем проекты с опозданием или перерасходом
        "zay": Zayav.objects.select_related("client", "ist")[:6],
        "sdel": Sdelka.objects.filter(status="rab").select_related("client", "ist")[:6],
        "bad_projects": [p for p in projects if p.otkl()][:6],
    }
    return rend(zapr, "glav.html", dan)


#заявки

class ZayFm(forms.Form):
    # форма регистрации новой заявки 
    fio = forms.CharField(label="ФИО / название клиента", max_length=100)
    type = forms.ChoiceField(label="Тип клиента", choices=Client.TYPES)
    phone = forms.CharField(label="Телефон", max_length=20, required=False)
    mess = forms.CharField(label="Мессенджер", max_length=60, required=False)
    email = forms.EmailField(label="Почта", required=False)
    ist = forms.ModelChoiceField(label="Источник обращения", queryset=Istoch.objects.filter(norm=True),
                                 empty_label="выберите источник",
                                 help_text="Обязателен. После регистрации изменить нельзя.")
    opis = forms.CharField(label="Описание запроса", widget=forms.Textarea(attrs={"rows": 3}), required=False)

    def clean_phone(self):
        # сразу приводим номер к норм виду
        return phone_ok(self.cleaned_data["phone"])

    def clean(self):
        d = super().clean()
        # проверяем чтоб хотя бы один контакт был указан
        if "phone" not in self.errors and not d.get("phone") and not d.get("mess", "").strip():
            raise forms.ValidationError("Заявка без телефона и мессенджера не принимается.")
        return d


@transaction.atomic
def reg(fio, type, phone, mess, email, ist, opis, manager):
    #ищем клиента по контактам, если нет то создаем нового
    phone = phone_ok(phone)
    cl = Client.dubl(phone, mess)
    if cl is None:
        cl = Client(fio=fio, type=type, phone=phone, mess=mess.strip(), email=email, ist=ist)
        cl.full_clean()
        cl.save()
    otkr = cl.sdelki.filter(status="rab").first()   # проверяем есть ли уже открытая сделка у клиента
    zay = Zayav(client=cl, ist=ist, phone=phone, mess=mess, opis=opis, manager=manager, povt=otkr is not None)
    zay.full_clean()
    zay.save()
    if otkr:
        # новую сделку не заводим, привязываем к старой
        zay.status = "rab"
        zay.save()
        return zay, otkr, True
    return zay, Sdelka.iz_zay(zay), False


def zlist(zapr):
    # список заявок с фильтрами по поиску, статусу и источнику
    otv = prov(zapr, *VSE)
    if otv:
        return otv
    g = zapr.GET
    items = Zayav.objects.select_related("client", "ist", "manager")
    if g.get("q"):
        items = items.filter(client__fio__icontains=g["q"])
    if g.get("status"):
        items = items.filter(status=g["status"])
    if g.get("ist"):
        items = items.filter(ist_id=g["ist"])
    return rend(zapr, "zlist.html", {"items": items[:300], "filters": g, "statuses": Zayav.STATUS,
                                     "isto": Istoch.objects.all()})


def znov(zapr):
    # страница создания новой заявки
    otv = prov(zapr, *RAB)
    if otv:
        return otv
    form = ZayFm(zapr.POST or None)
    if zapr.method == "POST" and form.is_valid():
        try:
            zay, sd, povt = reg(manager=zapr.user, **form.cleaned_data)
        except ValidationError as e:
            form.add_error(None, e)
        else:
            if povt:
                messages.warning(zapr, f"Повторное обращение клиента: новая сделка не создана, заявка привязана к сделке №{sd.pk}.")
            else:
                messages.success(zapr, f"Заявка №{zay.pk} зарегистрирована, создана сделка №{sd.pk}.")
            return redirect(sd)
    return rend(zapr, "forma.html", {"form": form, "title": "Новая заявка", "back_url": "zlist",
                                     "help_text": "Нужен телефон или мессенджер. Источник потом поменять нельзя."})


def zkart(zapr, pk):
    # карточка одной заявки
    otv = prov(zapr, *VSE)
    if otv:
        return otv
    return rend(zapr, "zkart.html", {"z": get_object_or_404(Zayav, pk=pk)})


#клиенты

class KliFm(forms.ModelForm):
    # форма для добавления и редактирования клиента
    class Meta:
        model = Client
        fields = ["fio", "type", "phone", "mess", "email", "bud", "status", "comment"]
        widgets = {"comment": forms.Textarea(attrs={"rows": 3})}

    def clean(self):
        d = super().clean()
        try:
            phone = phone_ok(d.get("phone", ""))
        except ValidationError:
            return d
        # проверяем чтобы не было дубликатов по телефону или мессенджеру
        cl = Client.dubl(phone, d.get("mess", ""), self.instance.pk)
        if cl:
            raise forms.ValidationError(f"Такой клиент уже есть: {cl.fio}.")
        return d


def klist(zapr):
    # список клиентов с поиском по фио, телефону или мессенджеру
    otv = prov(zapr, *VSE)
    if otv:
        return otv
    g = zapr.GET
    items = Client.objects.select_related("ist")
    if g.get("q"):
        q = g["q"]
        items = items.filter(fio__icontains=q) | items.filter(phone__icontains=q) | items.filter(mess__icontains=q)
    if g.get("status"):
        items = items.filter(status=g["status"])
    if g.get("ist"):
        items = items.filter(ist_id=g["ist"])
    return rend(zapr, "klist.html", {"items": items[:300], "filters": g, "statuses": Client.STATUS,
                                     "isto": Istoch.objects.all()})


def knov(zapr):
    # создание клиента вручную
    otv = prov(zapr, *RAB)
    if otv:
        return otv
    return zapol(zapr, KliFm, None, "Новый клиент", "klist")


def kizm(zapr, pk):
    # редактирование карточки клиента
    otv = prov(zapr, *RAB)
    if otv:
        return otv
    cl = get_object_or_404(Client, pk=pk)
    return zapol(zapr, KliFm, cl, "Изменение клиента", "kkart", back_pk=cl.pk)


def kkart(zapr, pk):
    otv = prov(zapr, *VSE)
    if otv:
        return otv
    cl = get_object_or_404(Client, pk=pk)
    return rend(zapr, "kkart.html", {"client": cl, "zay": cl.zayavki.all(), "sdel": cl.sdelki.all(),
                                     "projects": cl.projects.all()})


#сделки

class SdFm(forms.ModelForm):
    class Meta:
        model = Sdelka
        fields = ["service", "itogi", "ndog", "ddog", "manager"]
        widgets = {"itogi": forms.Textarea(attrs={"rows": 3}), "ddog": datpol()}

def slist(zapr):
    # список сделок с фильтрацией по этапу, статусу и источнику
    otv = prov(zapr, *VSE)
    if otv:
        return otv
    g = zapr.GET
    items = Sdelka.objects.select_related("client", "ist")
    if g.get("step"):
        items = items.filter(step=g["step"])
    if g.get("status"):
        items = items.filter(status=g["status"])
    if g.get("ist"):
        items = items.filter(ist_id=g["ist"])
    return rend(zapr, "slist.html", {"items": items[:300], "filters": g, "steps": STEPS, "statuses": Sdelka.STATUS,
                                     "isto": Istoch.objects.all()})


def skart(zapr, pk):
    # карточка сделки со сметой, историей переходов и воронкой
    otv = prov(zapr, *VSE)
    if otv:
        return otv
    s = get_object_or_404(Sdelka, pk=pk)
    
    bar = [(code, name, CODES.index(code) <= s.max_step) for code, name in STEPS]
    return rend(zapr, "skart.html", {"s": s, "net": s.empty_fields(), "stroki": s.stroki.select_related("prais"),
                                     "history": s.history.all(), "bar": bar, "prais": Prais.objects.all(),
                                     "next_step": dict(STEPS).get(s.next_step()),
                                     "project": getattr(s, "project", None)})


def sizm(zapr, pk):
    # изменение данных сделки
    otv = prov(zapr, *RAB)
    if otv:
        return otv
    s = get_object_or_404(Sdelka, pk=pk)
    if s.status != "rab":
        messages.error(zapr, "Закрытую сделку менять нельзя.")
        return redirect(s)
    return zapol(zapr, SdFm, s, "Данные сделки", "skart", back_pk=s.pk)


def sdal(zapr, pk):
    # кнопка перевода на след этап
    otv = prov(zapr, *RAB)
    if otv:
        return otv
    s = get_object_or_404(Sdelka, pk=pk)
    if zapr.method == "POST":
        try:
            s.dalee()
            messages.success(zapr, f"Сделка переведена на этап «{s.get_step_display()}».")
        except ValidationError as e:
            messages.error(zapr, " ".join(e.messages))
    return redirect(s)


def sotk(zapr, pk):
    # закрытие сделки с отказом клиента
    otv = prov(zapr, *RAB)
    if otv:
        return otv
    s = get_object_or_404(Sdelka, pk=pk)
    if zapr.method == "POST":
        try:
            s.otkaz(zapr.POST.get("prich", ""))
            messages.warning(zapr, "Сделка закрыта с отказом, проект не создается")
        except ValidationError as e:
            messages.error(zapr, " ".join(e.messages))
    return redirect(s)


def sdob(zapr, pk):
    # добавляем работу из прайс-листа в расчет и пересчитываем сумму
    otv = prov(zapr, *RAB)
    if otv:
        return otv
    s = get_object_or_404(Sdelka, pk=pk)
    if zapr.method == "POST" and s.status == "rab":
        pr = Prais.objects.filter(pk=zapr.POST.get("prais")).first()
        try:
            kol = float(zapr.POST.get("kol", "0").replace(",", "."))
        except ValueError:
            kol = 0
        if pr and kol > 0:
            Stroka.objects.create(sdel=s, prais=pr, kol=kol, price=pr.price)
            s.calc_total()
        else:
            messages.error(zapr, "Выберите работу и укажите количество больше нуля")
    return redirect(s)


def sudal(zapr, pk, ps):
    # удаляем строку из сметы сделки и пересчитываем
    otv = prov(zapr, *RAB)
    if otv:
        return otv
    s = get_object_or_404(Sdelka, pk=pk)
    if zapr.method == "POST" and s.status == "rab":
        Stroka.objects.filter(pk=ps, sdel=s).delete()
        s.calc_total()
    return redirect(s)


#проекты

class ProFm(forms.ModelForm):
    # создание проекта
    class Meta:
        model = Project
        fields = ["sdel", "name", "manager", "start_date", "end_date", "bud"]
        widgets = {"start_date": datpol(), "end_date": datpol()}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["sdel"].queryset = Sdelka.objects.filter(status="vyig", project__isnull=True)
        # чтоб в выпадающем списке сразу было видно клиента и номер договора
        self.fields["sdel"].label_from_instance = lambda s: f"№{s.pk}, {s.client}, договор {s.ndog or 'без номера'}"


class ProIzm(forms.ModelForm):
    # форма редактирования уже сущ. проекта
    class Meta:
        model = Project
        fields = ["name", "manager", "start_date", "end_date", "fakt", "bud", "rash", "status"]
        widgets = {"start_date": datpol(), "end_date": datpol(), "fakt": datpol()}


def plist(zapr):
    # список проектов с поиском по названию и фильтром по статусу
    otv = prov(zapr, *VSE)
    if otv:
        return otv
    g = zapr.GET
    items = Project.objects.select_related("client", "manager")
    if g.get("q"):
        items = items.filter(name__icontains=g["q"])
    if g.get("status"):
        items = items.filter(status=g["status"])
    return rend(zapr, "plist.html", {"items": items[:300], "filters": g, "statuses": Project.STATUS})


def pnov(zapr):
    otv = prov(zapr, *RAB)
    if otv:
        return otv
    ish = {"start_date": date.today(), "manager": zapr.user}
    sd = Sdelka.objects.filter(pk=zapr.GET.get("sdel")).first()
    if sd:
        ish.update(sdel=sd, bud=sd.total, name=f"Ремонт: {sd.client}", manager=sd.manager)
    return zapol(zapr, ProFm, None, "Новый проект (по договору)", "plist", ish=ish)


def pkart(zapr, pk):
    # карточка проекта со списком его задач
    otv = prov(zapr, *VSE)
    if otv:
        return otv
    p = get_object_or_404(Project, pk=pk)
    return rend(zapr, "pkart.html", {"project": p, "tasks": p.tasks.all()})


def pizm(zapr, pk):
    # изменение сроков, бюджета и статуса проекта
    otv = prov(zapr, *RAB)
    if otv:
        return otv
    p = get_object_or_404(Project, pk=pk)
    return zapol(zapr, ProIzm, p, "Данные проекта", "pkart", back_pk=p.pk)


def pzad(zapr, pk):
    # быстрое добавление задачи внутри карточки проекта
    otv = prov(zapr, *RAB)
    if otv:
        return otv
    p = get_object_or_404(Project, pk=pk)
    if zapr.method == "POST":
        name = zapr.POST.get("name", "").strip()
        srok = zapr.POST.get("srok") or None
        if name:
            Task.objects.create(project=p, name=name, otv=zapr.POST.get("otv", ""), srok=srok)
        else:
            messages.error(zapr, "Напишите название задачи.")
    return redirect(p)


def pgot(zapr, pk, pz):
    # отметить задачу выполненной / невыполненной 
    otv = prov(zapr, *RAB)
    if otv:
        return otv
    t = get_object_or_404(Task, pk=pz, project_id=pk)
    if zapr.method == "POST":
        t.done = not t.done
        t.done_date = date.today() if t.done else None
        t.save()
    return redirect(t.project)


#источники

class IstFm(forms.ModelForm):
    # форма источника заявок
    class Meta:
        model = Istoch
        fields = ["name", "opis", "norm"]


def ilist(zapr):
    # список всех ист
    otv = prov(zapr, *VSE)
    if otv:
        return otv
    return rend(zapr, "ilist.html", {"items": Istoch.objects.all()})


def inov(zapr):
    # добавление нового ист
    otv = prov(zapr, *D)
    if otv:
        return otv
    return zapol(zapr, IstFm, None, "Новый источник", "ilist", next_url="ilist")


def iizm(zapr, pk):
    # редактирование ист
    otv = prov(zapr, *D)
    if otv:
        return otv
    return zapol(zapr, IstFm, get_object_or_404(Istoch, pk=pk), "Изменение источника", "ilist", next_url="ilist")


#дашборд

def perzap(zapr):
    # из адресной строки берем выбранный период и источники
    g = zapr.GET
    kv = schet.kvarts()
    pos = Zayav.objects.order_by("-date").values_list("date", flat=True).first()
    if pos:
        t = timezone.localtime(pos)
        mol = (t.year, (t.month - 1) // 3 + 1)   # по умолчанию берем квартал последней заявки
    else:
        mol = kv[0]
    per = g.get("per") or f"{mol[0]}-{mol[1]}"
    d1 = d2 = None
    if per == "svoi":
        # если пользователь задал свой диапазон дат, пробуем распарсить
        try:
            d1 = date.fromisoformat(g.get("d1", ""))
            d2 = date.fromisoformat(g.get("d2", ""))
        except ValueError:
            per = f"{mol[0]}-{mol[1]}"
    if per != "svoi":
        # иначе считаем начало и конец выбранного квартала
        try:
            year, k = map(int, per.split("-"))
            d1, d2 = schet.kvart(year, k)
        except (ValueError, KeyError):
            per = f"{mol[0]}-{mol[1]}"
            d1, d2 = schet.kvart(*mol)
    # если даты перепутали местами  просто меняем их
    if d2 < d1:
        d1, d2 =d2, d1
    ids = [int(x) for x in g.getlist("ist") if x.isdigit()]
    return per, d1, d2, ids, kv


def dash(zapr):
    otv = prov(zapr, *D)
    if otv:
        return otv
    per, d1, d2, ids, kv = perzap(zapr)
    dan = schet.schit(d1, d2, ids)
    dan.update({"per": per, "d1": d1, "d2": d2, "ids": ids, "isto": Istoch.objects.filter(norm=True),
                "kvs": [(f"{y}-{k}", schet.kvnaz(y, k)) for y, k in kv], "qs": zapr.GET.urlencode()})
    return rend(zapr, "dash.html", dan)