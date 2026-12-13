# заполняем базу случайными тестовыми данными
import os
import random
from datetime import date, datetime, time, timedelta
from decimal import Decimal

import django

# подключаем настройки django до импорта моделей
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "crm_project.settings")
django.setup()

from django.contrib.auth.models import User
from django.utils import timezone

from crm.models import (CODES, Client, History, Istoch, Prais, Project, Sdelka, Sotr, Stroka, Task, Zayav)

# справочники и заготовки для генерации
ISTOCHNIKI =["Рекомендации", "Сайт", "Другое", "VK", "Радио", "Наружная реклама"]
MAN_NAMES=["Александр", "Дмитрий", "Сергей", "Андрей", "Игорь", "Павел", "Виктор", "Максим"]
WOMAN_NAMES=["Мария", "Екатерина", "Ольга", "Наталья", "Анна", "Татьяна", "Елена", "Юлия"]
FAM=[("Иванов", "Иванова"), ("Петров", "Петрова"), ("Смирнов", "Смирнова"), ("Кузнецов", "Кузнецова"),
       ("Попов", "Попова"), ("Васильев", "Васильева"), ("Соколов", "Соколова"), ("Михайлов", "Михайлова"),
       ("Новиков", "Новикова"), ("Федоров", "Федорова"), ("Морозов", "Морозова"), ("Волков", "Волкова"),
       ("Алексеев", "Алексеева"), ("Лебедев", "Лебедева"), ("Семенов", "Семенова"), ("Егоров", "Егорова")]
COMPANIES=["ООО «Стройдом»", "ООО «Ремонт Плюс»", "ООО «Альфа»", "ИП Васильев", "ООО «Уют»", "ООО «Бригада»"]
PRICH=["Выбрал другую компанию", "Слишком высокая стоимость", "Отложил ремонт", "Не вышел на связь"]
SERVICES=["Комплексный проект", "Разовая услуга", "Проектирование и расчёт", "Сопровождение"]
PRAIS=[("Капитальный ремонт", 9500), ("Косметический ремонт", 4200), ("Электромонтаж", 1800),
         ("Сантехнические работы", 1500), ("Отделка стен", 2600), ("Устройство стяжки", 900),
         ("Дизайн-проект", 1200)]
TASKS=["Замеры и смета", "Черновые работы", "Инженерные коммуникации", "Чистовая отделка", "Сдача объекта"]


def get_name():
    # собираем случайное фио 
    fam=random.choice(FAM)
    if random.random() < 0.5:
        return random.choice(MAN_NAMES)+" "+fam[0]
    return random.choice(WOMAN_NAMES)+" "+fam[1]


def make_time(d, hour=12):
    # дата и время
    return timezone.make_aware(datetime.combine(d, time(hour, random.randint(0, 59))))


# фиксируем seed чтобы данные при каждом запуске были одинаковыми
random.seed(2026)

# сначала чистим старые данные в правилтном порядке
for m in (Task, Project, History, Stroka, Sdelka, Zayav, Client, Prais, Istoch):
    m.objects.all().delete()

# создаем сотрудников с разными ролями
users={}
for username, role, first_name, last_name, password in [
    ("manager","men", "Мария", "Орлова", "manager123"),
    ("manager2", "men", "Игорь", "Белов", "manager123"),
    ("marketer", "mar","Анна", "Громова", "marketer123"),
    ("director", "dir", "Виктор","Лебедев","director123"),
]:
    u, new=User.objects.get_or_create(username=username, defaults={"first_name": first_name, "last_name": last_name})
    if new:
        u.set_password(password)
        u.save()
    Sotr.objects.get_or_create(user=u, defaults={"role": role})
    users[username]=u
managers=[users["manager"],users["manager2"]]

# заполняем прайс-лист и источники
prais =[Prais.objects.create(name=n, price=c) for n, c in PRAIS]
isto =[Istoch.objects.create(name=n, opis="Тестовый источник") for n in ISTOCHNIKI]

phones=set()
today=date(2026, 12, 6)

# генерируем 120 случайных заявок и сделок по ним
for _ in range(120):
    mes=random.randint(7, 9)
    created=make_time(date(2026, mes, random.randint(1, 28)), random.randint(9, 18))

    # подбираем уникальный номер телефона
    while True:
        phone = "+7"+str(random.randint(9000000000, 9999999999))
        if phone not in phones:
            phones.add(phone)
            break

    ist=random.choice(isto)
    is_company=random.random() < 0.15
    cl=Client.objects.create(
        fio=random.choice(COMPANIES) if is_company else get_name(),
        phone=phone,
        ist=ist,
        type="yur" if is_company else "fiz",
        date=created,
        bud=Decimal(random.randrange(100, 400) * 1000),
    )
    zay=Zayav.objects.create(
        client=cl,
        ist=ist,
        phone=phone,
        opis = "Ремонт помещения",
        manager=random.choice(managers),
        date=created,
    )

    sd=Sdelka.iz_zay(zay)
    sd.service=random.choice(SERVICES)

    # случайно выбираем до какого этапа дошла сделка
    max_step=random.choices([0, 1, 2, 3, 4, 5], weights=[15, 20, 15, 15, 10, 25])[0]
    t=created
    for n in range(1, max_step+1):
        t=t+timedelta(days=random.randint(1, 6))
        History.objects.filter(sdel=sd, vyhod__isnull=True).update(vyhod=t)
        History.objects.create(sdel=sd, step=CODES[n], vhod=t)
        sd.step=CODES[n]
        if n == 2:
            sd.itogi="Согласовали объем и сроки"
        if n == 3:
            sd.dras=t.date()
    sd.max_step=max_step

    # если дошли до расчета стоимости или дальше то накидываем пару позиций из прайса
    if max_step >= 3:
        for pr in random.sample(prais, random.randint(1, 3)):
            Stroka.objects.create(sdel=sd,prais=pr, kol=Decimal(random.randint(5, 40)), price=pr.price)
        sd.calc_total()

    if max_step == 5:
        # сделка заключена
        sd.status="vyig"
        sd.close_date=t
        sd.ndog=f"Д-2026-{sd.pk:03d}"
        sd.ddog=t.date()
        zay.status = "dog"
        cl.status="akt"
        cl.save()

        # по большинству заключенных сделок сразу заводим проект
        if random.random() < 0.8:
            start_date=t.date()+timedelta(days=random.randint(2, 10))
            end_date=start_date+timedelta(days=random.randint(35, 90))
            done=random.random() < 0.4
            opozd=random.random() < 0.2
            fakt=None
            if done:
                fakt=end_date+timedelta(days=random.randint(2, 12)) if opozd else end_date - timedelta(days=random.randint(0, 7))
            elif opozd:
                end_date=max(start_date+timedelta(days=10), today - timedelta(days=random.randint(3, 20)))

            bud=sd.total or Decimal(random.randrange(120, 350) * 1000)
            if random.random() < 0.15:
                rash=bud * Decimal(random.uniform(1.02, 1.15))   # иногда бывает перерасход
            elif done:
                rash=bud * Decimal(random.uniform(0.85, 1.0))
            else:
                rash=bud *Decimal(random.uniform(0.2, 0.8))

            pr=Project.objects.create(
                sdel=sd,
                client=cl,
                name=f"Ремонт: {cl.fio}",
                manager=sd.manager,
                start_date=start_date,
                end_date=end_date,
                fakt=fakt,
                bud=bud,
                rash=rash.quantize(Decimal("1")),
                status="gotov" if done else "rab",
            )
            for task_name in TASKS:
                gt=done or random.random() < 0.45
                Task.objects.create(
                    project=pr,
                    name=task_name,
                    otv=random.choice(["Бригада 1", "Бригада 2"]),
                    srok=start_date+timedelta(days=random.randint(5, 60)),
                    done=gt,
                    done_date=start_date+timedelta(days=10) if gt else None,
                )
    elif random.random() < 0.65:
        # часть уходит в отказ
        sd.status ="otk"
        sd.prich=random.choice(PRICH)
        sd.close_date=t+timedelta(days=random.randint(1, 5))
        History.objects.filter(sdel=sd, vyhod__isnull=True).update(vyhod=sd.close_date)
        zay.status="otk"
    else:
        # остальные остаются в работе
        zay.status="nov" if max_step ==0 else "rab"

    sd.save()
    zay.save()

print("Тестовые данные созданы")
print("Логины: manager/manager123, marketer/marketer123, director/director123")