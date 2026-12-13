# тут считаем показатели для дашборда
from datetime import date, datetime, time, timedelta

from django.db.models import Count, Sum
from django.utils import timezone

from .models import STEPS, Istoch, Project, Sdelka, Zayav

MES=["Янв", "Фев", "Мар","Апр", "Май", "Июн", "Июл", "Авг", "Сен", "Окт", "Ноя", "Дек"]
RIM={1: "I", 2: "II", 3: "III", 4: "IV"}


def kvart(year, kv):
    # первый и последний день квартала
    start=date(year, 3*kv - 2, 1)
    if kv ==4:
        end=date(year, 12, 31)
    else:
        # последний день =день перед началом следующего квартала
        end=date(year, 3*kv + 1, 1) - timedelta(days=1)
    return start, end


def kvnaz(year, kv):
    return f"{RIM[kv]} квартал {year}"


def kvarts():
    # кварталы, в которых есть заявки 
    res=set()
    for d in Zayav.objects.dates("date","month"):
        res.add((d.year, (d.month - 1) // 3 + 1))
    today=timezone.localdate()
    res.add((today.year, (today.month - 1) // 3 + 1))
    return sorted(res, reverse=True)


def den(x):
    #из 111111 в "111 111"
    return f"{int(x):,}".replace(",", " ")


def proc(a, b):
    # считаем процент
    return round(a*100 / b, 1) if b else None


def ptxt(x):
    # перевод процентов в текст с запятой 
    return "-" if x is None else f"{x:.1f}".replace(".", ",") + " %"


def schit(d1, d2, ids=None):
    t1=timezone.make_aware(datetime.combine(d1, time.min))
    t2=timezone.make_aware(datetime.combine(d2 + timedelta(days=1), time.min))

    # берем только корректные источникии фильтруем если выбраны конкретные
    isto=Istoch.objects.filter(norm=True)
    if ids:
        isto=isto.filter(pk__in=ids)
    nom=[i.pk for i in isto]

    zay=Zayav.objects.filter(date__gte=t1, date__lt=t2, ist_id__in=nom, povt=False)
    vyig=Sdelka.objects.filter(status="vyig", close_date__gte=t1, close_date__lt=t2, ist_id__in=nom)

    # группируем кол-во заявок и суммы сделок по каждому ист
    zm=dict(zay.values_list("ist_id").annotate(n=Count("id")))
    dm={r["ist_id"]: (r["n"], r["s"] or 0)
          for r in vyig.values("ist_id").annotate(n=Count("id"), s=Sum("total"))}

    # собираем таблицу по ист
    rows=[]
    for i in isto:
        z=zm.get(i.pk, 0)
        d, s=dm.get(i.pk, (0, 0))
        if not z and not d:
            # пустые источники без заявок и сделок не показываем
            continue
        k=proc(d, z)  # конверсия
        ch=round(s / d) if d else None  # ср чек
        rows.append({"name": i.name, "z": z, "d": d, "k": k, "kt": ptxt(k), "s": den(s),
                     "ch": ch, "cht": den(ch) if ch else "-", "chk": round(ch / 1000) if ch else 0})

    # общие итоги по всем выбранным ист
    Z=sum(r["z"] for r in rows)
    D=sum(r["d"] for r in rows)
    S=sum(float(dm[i.pk][1]) for i in isto if i.pk in dm)

    # столбики для графиков
    kbar=sorted([r for r in rows if r["k"] is not None], key=lambda r: -r["k"])
    mk=max([r["k"] for r in kbar] + [1])
    for r in kbar:
        r["wk"]=int(r["k"]*100 / mk)

    cbar=sorted([r for r in rows if r["ch"]], key=lambda r: -r["ch"])
    mc=max([r["ch"] for r in cbar] + [1])
    for r in cbar:
        r["wc"]=int(r["ch"]*100 / mc)

    # динамика по месяцам внутри выбранного периода
    mesy={}
    y, m= d1.year, d1.month
    while (y, m) <= (d2.year, d2.month):
        # если период захватывает разные годы, дописываем год к названию месяца
        mesy[(y, m)]={"name": MES[m - 1] + (f" {y}" if d1.year != d2.year else ""), "z": 0, "d": 0}
        y, m=(y + 1, 1) if m == 12 else (y, m + 1)
    for dt in zay.values_list("date", flat=True):
        t=timezone.localtime(dt)
        mesy[(t.year, t.month)]["z"] += 1
    for dt in vyig.values_list("close_date", flat=True):
        t=timezone.localtime(dt)
        mesy[(t.year, t.month)]["d"] += 1
    mesy=list(mesy.values())
    mx=max([x["z"] for x in mesy] + [x["d"] for x in mesy] + [1])
    for x in mesy:
        x["hz"]=int(x["z"]*150 / mx)# высота столбика
        x["hd"]=int(x["d"]*150 /mx)

    # сколько сделок дошло до каждого этапа воронки
    mm=list(Sdelka.objects.filter(date__gte=t1, date__lt=t2, ist_id__in=nom).values_list("max_step", flat=True))
    voron=[]
    for n, (code, name) in enumerate(STEPS):
        kol= sum(1 for x in mm if x >= n)
        voron.append({"name": name, "n": kol})
    top=max(voron[0]["n"], 1)   # ширина первого этапа 100% а остальные относительно него
    for v in voron:
        v["w"]=int(v["n"]*100 / top)

    # проекты, которые начались в выбранном периоде
    projects=list(Project.objects.filter(start_date__gte=d1, start_date__lte=d2, sdel__ist_id__in=nom))
    total=len(projects)
    srok=sum(1 for p in projects if not p.opozd())
    total_bud=sum(p.bud for p in projects)
    proek={
        "active": sum(1 for p in projects if p.status != "gotov"),
        "done": sum(1 for p in projects if p.status== "gotov"),
        "total": total,
        "srok": f"{round(srok*100 / total)}% ({srok} из {total})" if total else "-",
        "perer": sum(1 for p in projects if p.perer()),
        "sum": den(total_bud),
        "sred": den(total_bud / total) if total else "-",
    }

    return {
        "z": Z, "d": D, "kt": ptxt(proc(D, Z)),
        "cht": (den(S / D) + " руб.") if D else "-",
        "ist": rows, "kbar": kbar,"cbar": cbar, "mes": mesy, "voron": voron, "proek": proek,
        "total": den(S), "ichk": den(S /D) if D else "-", "has_data": bool(Z or D or total),
    }