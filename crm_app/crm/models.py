import re
from datetime import date

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.urls import reverse
from django.utils import timezone

ROLES=[("men", "Менеджер"), ("mar","Маркетолог"), ("dir", "Руководитель")]

STEPS= [
    ("nov", "Новая заявка"),
    ("svyaz", "Связались"),
    ("kons", "Консультация"),
    ("rasch", "Расчёт стоимости"),
    ("pere", "Переговоры"),
    ("dog", "Заключена"),
]
# отдельно список кодов чтобы удобно было индекс искать
CODES=[e[0] for e in STEPS]


def phone_ok(phone):
    # приводим телефон к норм. виду 
    phone =(phone or "").strip()
    if not phone:
        return ""
    cif=re.sub(r"\D", "",phone)   # убираем все кроме цифр
    if len(cif) == 11 and cif[0] in "78":
        cif="7" +cif[1:]
    elif len(cif) == 10:
        cif="7" + cif
    else:
        raise ValidationError("Неверный формат телефона. Пример: +7 900 123-45-67")
    return "+" + cif


class Sotr(models.Model):
    # пользователь + его роль
    user=models.OneToOneField(User, on_delete=models.CASCADE, verbose_name="Пользователь")
    role= models.CharField("Роль", max_length=5, choices=ROLES, default="men")

    class Meta:
        verbose_name="Сотрудник"
        verbose_name_plural="Сотрудники"

    def __str__(self):
        return f"{self.user.get_full_name() or self.user.username} ({self.get_role_display()})"


class Istoch(models.Model):
    # справочник источников заявок  
    name=models.CharField("Название", max_length=60, unique=True)
    opis=models.CharField("Описание", max_length=200, blank=True)
    norm=models.BooleanField("Корректный (учитывать в аналитике)", default=True)

    class Meta:
        verbose_name="Источник"
        verbose_name_plural="Источники"
        ordering = ["name"]

    def __str__(self):
        return self.name


class Client(models.Model):
    # база клиентов компании
    TYPES=[("fiz", "Физическое лицо"), ("yur", "Юридическое лицо")]
    STATUS=[("pot", "Потенциальный"), ("akt", "Активный"), ("neakt", "Неактивный")]

    fio=models.CharField("ФИО / название", max_length=100)
    type=models.CharField("Тип клиента", max_length=3, choices=TYPES, default="fiz")
    phone=models.CharField("Телефон", max_length=16, blank=True)
    mess=models.CharField("Мессенджер", max_length=60, blank=True)
    email=models.EmailField("Почта", blank=True)
    bud=models.DecimalField("Бюджет, руб.", max_digits=12, decimal_places=2, null=True, blank=True)
    status=models.CharField("Статус", max_length=5, choices=STATUS, default="pot")
    ist=models.ForeignKey(Istoch, on_delete=models.PROTECT, null=True, blank=True,
                            verbose_name="Источник первого обращения")
    comment=models.TextField("Комментарий", blank=True)
    date=models.DateTimeField("Создан", default=timezone.now)

    class Meta:
        verbose_name="Клиент"
        verbose_name_plural="Клиенты"
        ordering=["-date"]

    def __str__(self):
        return self.fio

    def get_absolute_url(self):
        return reverse("kkart", args=[self.pk])

    def clean(self):
        # проверяем телефон и чтоб хотя бы один контакт был заполнен
        self.phone = phone_ok(self.phone)
        if not self.phone and not self.mess.strip():
            raise ValidationError("Укажите телефон или мессенджер клиента.")

    @staticmethod
    def dubl(phone, mess, kro=None):
        # ищем клиента с таким же телефоном или мессенджером 
        q=models.Q(pk__in=[])
        if phone:
            q |= models.Q(phone=phone)
        if mess:
            q |= models.Q(mess__iexact=mess.strip())
        res=Client.objects.filter(q)
        if kro:
            res=res.exclude(pk=kro)   # при редактировании исключаем самого себя
        return res.first()


class Zayav(models.Model):
    # входящая заявка от клиента
    STATUS=[("nov", "новая"), ("rab", "в работе"), ("dog", "договор заключен"), ("otk", "отказ")]

    client=models.ForeignKey(Client, on_delete=models.PROTECT, related_name="zayavki", verbose_name="Клиент")
    ist=models.ForeignKey(Istoch, on_delete=models.PROTECT, related_name="zayavki", verbose_name="Источник")
    phone=models.CharField("Телефон", max_length=16, blank=True)
    mess=models.CharField("Мессенджер", max_length=60, blank=True)
    opis=models.TextField("Описание запроса", blank=True)
    status=models.CharField("Статус", max_length=5, choices=STATUS, default="nov")
    povt=models.BooleanField("Повторная", default=False)
    manager=models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True,
                                verbose_name="Менеджер")
    date=models.DateTimeField("Поступила", default=timezone.now)

    class Meta:
        verbose_name="Заявка"
        verbose_name_plural="Заявки"
        ordering = ["-date"]

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.ist0=self.ist_id  # запоминаем источник, чтобы потом его нельзя было поменять

    def __str__(self):
        return f"Заявка №{self.pk}"

    def get_absolute_url(self):
        return reverse("zkart", args=[self.pk])

    def clean(self):
        self.phone=phone_ok(self.phone)
        if not self.phone and not self.mess.strip():
            raise ValidationError("Заявка без телефона и мессенджера не принимается.")

    def save(self, *a, **kw):
        # не даем поменять источник у уже сохраненной заявки
        if self.pk and self.ist0 and self.ist_id != self.ist0:
            raise ValidationError("Источник нельзя менять после регистрации заявки.")
        super().save(*a, **kw)
        self.ist0=self.ist_id


class Sdelka(models.Model):
    # сделка по воронке продаж 
    STATUS=[("rab", "в работе"), ("vyig", "заключена"), ("otk", "отказ")]

    zayav=models.OneToOneField(Zayav, on_delete=models.PROTECT, related_name="sdelka")
    client=models.ForeignKey(Client, on_delete=models.PROTECT, related_name="sdelki", verbose_name="Клиент")
    ist=models.ForeignKey(Istoch, on_delete=models.PROTECT, related_name="sdelki", verbose_name="Источник")
    manager=models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="Менеджер")
    step=models.CharField("Этап", max_length=6, choices=STEPS, default="nov")
    status=models.CharField("Статус", max_length=5, choices=STATUS, default="rab")
    max_step=models.PositiveSmallIntegerField("Самый дальний этап", default=0)
    service=models.CharField("Тип услуги", max_length=80, blank=True)
    itogi=models.TextField("Итоги консультации", blank=True)
    total=models.DecimalField("Стоимость работ, руб.", max_digits=14, decimal_places=2, default=0)
    dras=models.DateField("Дата расчёта", null=True, blank=True)
    ndog=models.CharField("Номер договора", max_length=40, blank=True)
    ddog=models.DateField("Дата договора", null=True, blank=True)
    prich=models.CharField("Причина отказа", max_length=200, blank=True)
    date=models.DateTimeField("Создана", default=timezone.now)
    close_date=models.DateTimeField("Закрыта", null=True, blank=True)

    class Meta:
        verbose_name="Сделка"
        verbose_name_plural="Сделки"
        ordering=["-date"]

    def __str__(self):
        return f"Сделка №{self.pk}"

    def get_absolute_url(self):
        return reverse("skart", args=[self.pk])

    @staticmethod
    def iz_zay(zay):
        # создаем сделку из заявки  + пишем первую запись в историю
        sd=Sdelka.objects.create(zayav=zay, client=zay.client, ist=zay.ist, manager=zay.manager, date=zay.date)
        History.objects.create(sdel=sd, step="nov", vhod=zay.date)
        return sd

    def next_step(self):
        # какой этап след 
        i=CODES.index(self.step)
        if self.status !="rab" or i== len(CODES) - 1:
            return None
        return CODES[i + 1]

    def empty_fields(self):
        # проверяем что еще надо заполнить, чтобы уйти с текущего этапа
        net=[]
        if self.step == "svyaz" and not self.service:
            net.append("тип услуги")
        if self.step == "kons" and not self.itogi:
            net.append("итоги консультации")
        if self.step == "rasch" and not self.stroki.exists():
            net.append("хотя бы одну работу из прайс-листа")
        if self.step == "pere":
            if not self.ndog:
                net.append("номер договора")
            if not self.ddog:
                net.append("дату договора")
            if self.total <= 0:
                net.append("стоимость работ")
        return net

    @transaction.atomic
    def dalee(self, time=None):
        # перевод сделки на след этап и обновление истории
        time=time or timezone.now()
        new_step=self.next_step()
        if new_step is None:
            raise ValidationError("Дальше перевести нельзя.")
        net=self.empty_fields()
        if net:
            raise ValidationError("Для перехода заполните: " + ", ".join(net) + ".")
        # закрываем прошлый этап и открываем новый
        History.objects.filter(sdel=self, vyhod__isnull=True).update(vyhod=time)
        History.objects.create(sdel=self, step=new_step, vhod=time)
        self.step=new_step
        self.max_step=max(self.max_step, CODES.index(new_step))
        if new_step=="rasch":
            self.dras=time.date()
        if new_step=="dog":
            # договор подписан, сделка заключена и клиент становится активным
            self.status="vyig"
            self.close_date=time
            self.client.status="akt"
            self.client.save()
        self.save()
        self.sinhr()

    @transaction.atomic
    def otkaz(self, prich, time=None):
        # закрытие сделки с отказом с причиной
        if self.status != "rab":
            raise ValidationError("Сделка уже закрыта.")
        if not prich.strip():
            raise ValidationError("Укажите причину отказа.")
        time=time or timezone.now()
        History.objects.filter(sdel=self, vyhod__isnull=True).update(vyhod=time)
        self.status="otk"
        self.prich = prich.strip()
        self.close_date = time
        self.save()
        self.sinhr()

    def sinhr(self):
        # меняем статус заявки в зависимости от состояния сделки
        z=self.zayav
        if self.status == "vyig":
            z.status="dog"
        elif self.status == "otk":
            z.status="otk"
        else:
            z.status="nov" if self.step == "nov" else "rab"
        z.save()

    def calc_total(self):
        # пересчитываем общую сумму по строкам сметы
        self.total=sum((s.calc_sum() for s in self.stroki.all()), 0)
        self.save()


class Prais(models.Model):
    # прайс-лист работ
    name=models.CharField("Вид работ", max_length=120)
    edin=models.CharField("Единица", max_length=20, default="кв. м")
    price=models.DecimalField("Цена за единицу, руб.",max_digits=12, decimal_places=2)

    class Meta:
        verbose_name="Позиция прайс-листа"
        verbose_name_plural="Прайс-лист"
        ordering=["name"]

    def __str__(self):
        return f"{self.name} ({self.price} руб./{self.edin})"


class Stroka(models.Model):
    # одна строка расчета стоимости в сделке
    sdel=models.ForeignKey(Sdelka, on_delete=models.CASCADE, related_name="stroki")
    prais=models.ForeignKey(Prais, on_delete=models.PROTECT)
    kol =models.DecimalField("Количество", max_digits=10, decimal_places=2)
    price=models.DecimalField("Цена", max_digits=12, decimal_places=2)

    def calc_sum(self):
        # сумма по конкретной строке
        return self.kol*self.price


class History(models.Model):
    # история этапов сделки 
    sdel=models.ForeignKey(Sdelka, on_delete=models.CASCADE, related_name="history")
    step=models.CharField(max_length=6, choices=STEPS)
    vhod=models.DateTimeField()
    vyhod=models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering=["vhod", "id"]

    def days(self):
        # сколько дней сделка провела на этом этапе
        end=self.vyhod or timezone.now()
        return max((end - self.vhod).days, 0)


class Project(models.Model): 
    STATUS = [("rab", "В работе"), ("pauza", "Приостановлен"), ("gotov", "Завершён")]

    sdel=models.OneToOneField(Sdelka, on_delete=models.PROTECT, related_name="project",
                                verbose_name="Сделка (договор)")
    client=models.ForeignKey(Client, on_delete=models.PROTECT, related_name="projects", editable=False)
    name=models.CharField("Название проекта", max_length=150)
    manager=models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="Менеджер")
    start_date=models.DateField("Начало (план)")
    end_date=models.DateField("Окончание (план)")
    fakt=models.DateField("Окончание (факт)", null=True, blank=True)
    bud=models.DecimalField("Бюджет, руб.", max_digits=14, decimal_places=2)
    rash=models.DecimalField("Расходы, руб.", max_digits=14, decimal_places=2, default=0)
    status=models.CharField("Статус", max_length=5, choices=STATUS, default="rab")

    class Meta:
        verbose_name="Проект"
        verbose_name_plural="Проекты"
        ordering = ["-start_date"]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("pkart",args=[self.pk])

    def clean(self):
        # проект можно создать только по заключенному договору, плюс проверка дат
        if self.sdel_id and not self.client_id:
            self.client=self.sdel.client
        if self.sdel_id and self.sdel.status != "vyig":
            raise ValidationError("Проект можно создать только по заключённому договору.")
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError("Дата окончания раньше даты начала.")
        if self.status == "gotov" and not self.fakt:
            raise ValidationError("Для завершённого проекта укажите фактическую дату окончания.")

    def save(self, *a, **kw):
        # автоматически подтягиваем клиента из сделки
        if self.sdel_id and not self.client_id:
            self.client=self.sdel.client
        super().save(*a, **kw)

    def opozd(self):
        # проект просрочен?
        if self.status == "gotov":
            return bool(self.fakt and self.fakt > self.end_date)
        return date.today() > self.end_date

    def perer(self):
        # расходы больше бюджета?
        return self.rash > self.bud

    def otkl(self):
        # есть ли хоть какое то отклонение
        return self.opozd() or self.perer()

    def lishn(self):
        # на сколько превышен бюджет
        return max(self.rash - self.bud,0)

    def progr(self):
        # процент выполненных задач по проекту
        if self.status == "gotov":
            return 100
        total=self.tasks.count()
        return round(self.tasks.filter(done=True).count()*100 / total) if total else 0


class Task(models.Model):
    # задача внутри проекта
    project=models.ForeignKey(Project, on_delete=models.CASCADE, related_name="tasks")
    name=models.CharField("Задача", max_length=200)
    otv=models.CharField("Ответственный", max_length=100, blank=True)
    srok=models.DateField("Срок", null=True, blank=True)
    done=models.BooleanField("Выполнена", default=False)
    done_date=models.DateField("Дата выполнения", null=True, blank=True)

    class Meta:
        verbose_name="Задача"
        verbose_name_plural="Задачи"
        ordering =["done", "srok", "id"]

    def prosr(self):
        # не выполнена и дедлайн уже прошел
        return not self.done and self.srok is not None and self.srok < date.today()