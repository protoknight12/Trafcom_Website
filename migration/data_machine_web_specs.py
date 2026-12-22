"""
Machine specs found on the web while drawing the realistic /factory3d models (owner's request 2026-12-22).
python -m migration.data_machine_web_specs (also listed in migration/run_once.py)
Safe to re-run: only lines with a label the card does not have yet are added, nothing is overwritten.
Dealer listings of exactly the same type, hence "≈" on sizes and weights; figures that depend on the options of a machine
(e.g. the Hurco's spindle speed) are left out. Nothing reliable was found for Star KJR-16, CSF 3015/700 and Eckert.
Also links the hall's Robodrill, which has no card yet, to its card.
"""
import sys

from app import app, db, HallMachine, ServiceMachineCard

SPECS = {                       # part of the card's title: lines
    'BMC 4020': ['Мощност на шпиндела: 15 kW', 'Макс. тегло на инструмент: 7 кг',
                 'Габарити (Д x Ш x В): ≈ 3350 x 2320 x 2670 мм', 'Тегло: ≈ 5 600 кг'],
    'TWIN 42': ['Макс. диаметър на прът: 42 мм', 'Револверни глави: 2 x 12 позиции (VDI 25)', 'Насрещен шпиндел: да',
                'Мощност на шпиндела: 28 / 22 kW', 'Габарити (Д x Ш x В): ≈ 4800 x 2200 x 2000 мм', 'Тегло: ≈ 5 300 - 6 000 кг'],
    'ROBODRILL': ['Обороти на шпиндела: до 10 000 об/мин', 'Мощност на шпиндела: 11 kW', 'Конус: BT30', 'Бърз ход: 48 м/мин',
                  'Габарити (Д x Ш x В): ≈ 2115 x 2040 x 2082 мм', 'Тегло: ≈ 2 100 кг'],
}


def main():
    sys.stdout.reconfigure(errors='replace')
    with app.app_context():
        for part, lines in SPECS.items():
            for card in ServiceMachineCard.query.filter(ServiceMachineCard.title.ilike(f'%{part}%')):
                have = {line.partition(':')[0].strip() for line in (card.specs_text or '').splitlines()}
                extra = [line for line in lines if line.partition(':')[0] not in have]
                card.specs_text = '\n'.join(([card.specs_text.rstrip()] if card.specs_text else []) + extra)
                print(f'{card.title}: {len(extra)} lines added')
        card = ServiceMachineCard.query.filter(ServiceMachineCard.title.ilike('%ROBODRILL%')).first()
        for hm in HallMachine.query.filter(HallMachine.name.ilike('%robodrill%'), HallMachine.card_id.is_(None)) if card else ():
            hm.card_id = card.id
            print(f'{hm.name}: linked to its card')
        db.session.commit()


if __name__ == '__main__':
    main()
