"""
Public cards on /services for every production machine (owner's request 2026-12-21), one per model.
Run once by hand: python -m migration.data_public_machine_cards
Safe to re-run: a card is matched by title; an existing value is replaced only where listed in FIXES,
missing spec lines are appended, and a picture is set only when its file is in static/img/machines.
Specs not already stored on the 'hall' cards come from maker / dealer pages found on 2026-12-21.
"""
import os
import sys

from app import app, db, Machine, ServiceMachineCard

MILL = 'ФРЕЗОВИ ЦЕНТРОВЕ'
SHEET = 'ЛАЗЕРНО РЯЗАНЕ И ОГЪВАНЕ'
MEASURE = 'ИЗМЕРВАНЕ И ДОВЪРШИТЕЛНА ОБРАБОТКА'
CUT = 'РАЗКРОЙ НА ЗАГОТОВКИ'
AUX = 'АВТОМАТИЗАЦИЯ И СПОМАГАТЕЛНО ОБОРУДВАНЕ'

# supplier and shipping lines of the internal ('hall') cards that do not belong on a public page
PRIVATE_LABELS = ('Доставчик', 'Тегло бруто')

# (title, section, series, description, picture, spec lines, title of the 'hall' card to copy specs from)
NEW = [
    ('FANUC ROBODRILL α-T21iFLa', MILL, '4-ОСНО ФРЕЗОВАНЕ',
     'Високоскоростен пробивно-фрезов център с 4-та ос за серийни детайли.', 'fanuc-robodrill-t21.jpg',
     ['Ход X / Y / Z: 700 / 400 / 330 мм', 'Оси: 4 (с въртяща 4-та ос)', 'Маса: 850 x 410 мм',
      'Магазин с инструменти: 21 позиции', 'Смяна на инструмент: 0,9 сек', 'Управление: FANUC 31i-A5'], None),
    ('DURMA AD-ES 2040', SHEET, 'АБКАНТ ПРЕСА',
     'Електрическа серво абкант преса за точно огъване на малки и средни детайли.', 'durma-ad-es-2040.jpg',
     [], 'DURMA AD-ES 2040'),
    ('ZEISS Vista', MEASURE, '3D КООРДИНАТНО ИЗМЕРВАНЕ',
     'CNC координатна измервателна машина за контрол на детайлите.', 'zeiss-cmm.jpg',
     ['Тип: CNC 3D координатна измервателна машина', 'Обхват X / Y / Z: 400 x 500 x 350 мм'], None),
    ('Karmetal 350 OSA PLC', CUT, 'ЛЕНТООТРЕЗНА МАШИНА',
     'Автоматична лентоотрезна машина за разкрой на пръти, тръби и профили.', 'karmetal-350.jpg',
     ['Макс. диаметър: 350 мм', 'Правоъгълен профил: 295 x 450 мм', 'Мощност: 4 kW',
      'Скорост на лентата: 25 - 90 м/мин', 'Управление: PLC, автоматично подаване'], None),
    ('Робот манипулатор LT1500-C-6', AUX, 'РОБОТИЗАЦИЯ',
     'Шестосен индустриален робот за обслужване на машини и манипулиране на детайли.', 'robot-lt1500-c-6.jpg',
     [], 'LT1500-C-6 роботизиран манипулатор'),
    ('Вакуумен подемник LS3015 (300 кг)', AUX, 'МАНИПУЛИРАНЕ НА ЛИСТОВЕ',
     'Вакуумен подемник за зареждане на листове към лазера.', 'polymeta-ls3015.jpg',
     [], 'LS3015 вакуумен подемник за листове (300 кг)'),
    ('Винтов компресор EM15H', AUX, 'СГЪСТЕН ВЪЗДУХ',
     'Винтов компресор с резервоар за захранване на машините със сгъстен въздух.', 'compressor-em15h.jpg',
     ['Мощност: 15 kW', 'Макс. налягане: 15 bar', 'Капацитет: 1,3 m³/мин', 'Резервоар: 400 л'], None),
]

# existing cards: fields to overwrite
FIXES = {
    'Harris PH3015 6000W': {
        'section_title': SHEET, 'series_label': 'FIBER LASER',
        'description': 'Файбър лазер 6 kW със затворена кабина и двуетажна обменна маса.',
        'specs_text': '\n'.join([
            'Работна площ: 3050 x 1530 мм', 'Мощност на лазера: 6 kW', 'Макс. скорост: 100 м/мин',
            'Макс. ускорение: 1,5 G', 'Позиционна точност: 0,03 мм', 'Повторяемост: 0,02 мм',
            'Смяна на палети: двуетажна обменна маса', 'Управление: CypCut (FSCut)',
            'Габарити (Д x Ш x В): 7900 x 2280 x 2490 мм', 'Тегло: 5750 кг']),
    },
    # the owner's machine is an SV-20R; the old name was wrong
    'STAR SVR-20': {
        'title': 'STAR SV-20R',
        'specs_text': '\n'.join([
            'Макс. диаметър: 20 мм', 'Макс. ход на главата: 205 мм', 'Обороти на шпиндела: до 10 000 об/мин',
            'Мощност на шпиндела: 3,7 / 5,5 kW', 'Револверна глава: 8 позиции',
            'Габарити (Д x Ш x В): 2730 x 1350 x 1865 мм', 'Тегло: 4150 кг']),
    },
}

# existing cards: spec lines added only when the card has no line with that label
MORE_SPECS = {
    'STAR KNC 32': ['Обороти на шпиндела: 150 - 6 000 об/мин'],
    'STAR KJR 16': ['Обороти на шпиндела: 300 - 10 000 об/мин', 'Мощност на шпиндела: 3,7 kW'],
    'Brown & Sharpe Derby 454 (CMM)': ['Обхват X / Y / Z: 457 x 508 x 406 мм'],
}

# existing cards without a picture: set it once the file is there
PICTURES = {'FIBER LASER ECKERT': 'eckert-fiber.jpg', 'STAR SV-20R': 'star-sv20r.jpg'}


def _picture(name):
    path = os.path.join(app.config['MACHINE_IMAGES_FOLDER'], name)
    return name if os.path.isfile(path) else None


def _hall_specs(title):
    card = ServiceMachineCard.query.filter_by(page='hall', title=title).first()
    if not card:
        return ''
    return '\n'.join(f'{k}: {v}' for k, v in card.specs if k not in PRIVATE_LABELS)


def main():
    sys.stdout.reconfigure(errors='replace')  # a Windows console cannot print every title
    with app.app_context():
        def public(title):
            return ServiceMachineCard.query.filter_by(page='services', kind='machine', title=title).first()

        for title, section, series, description, picture, specs, hall_title in NEW:
            card = public(title)
            if not card:
                card = ServiceMachineCard(page='services', kind='machine', title=title, section_title=section,
                                          series_label=series, description=description,
                                          specs_text='\n'.join(specs) or _hall_specs(hall_title))
                db.session.add(card)
                print('new:', title)
            card.image_filename = card.image_filename or _picture(picture)

        for title, fields in FIXES.items():
            card = public(title)
            if card:
                for name, value in fields.items():
                    setattr(card, name, value)
                print('fixed:', title)

        for title, lines in MORE_SPECS.items():
            card = public(title)
            if card:
                have = {label for label, _ in card.specs}
                extra = [line for line in lines if line.split(':')[0] not in have]
                if extra:
                    card.specs_text = '\n'.join([card.specs_text or ''] + extra).strip()
                    print('specs:', title)

        for title, picture in PICTURES.items():
            card = public(title)
            if card and not card.image_filename and _picture(picture):
                card.image_filename = picture
                print('picture:', title)

        for machine in Machine.query.filter_by(name='STAR SVR-20'):
            machine.name = 'STAR SV-20R'

        db.session.commit()


if __name__ == '__main__':
    main()
