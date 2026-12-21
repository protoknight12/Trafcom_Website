"""The public-machine-cards data step: creates each card once, fixes the laser's section, keeps private lines out."""
from app import app, db, Machine, ServiceMachineCard
from migration.data_public_machine_cards import NEW, SHEET, main

with app.app_context():
    db.create_all()
    db.session.add(ServiceMachineCard(page='services', title='Harris PH3015 6000W', section_title='ФРЕЗОВИ ЦЕНТРОВЕ'))
    db.session.add(ServiceMachineCard(page='services', title='STAR KJR 16', specs_text='Макс. диаметър: 16 мм'))
    db.session.add(ServiceMachineCard(page='hall', title='LS3015 вакуумен подемник за листове (300 кг)',
                                      specs_text='Товароносимост: 300 кг\nДоставчик: X'))
    db.session.add(ServiceMachineCard(page='services', title='STAR SVR-20', specs_text='Тип: Swiss'))
    db.session.add(Machine(name='STAR SVR-20'))
    db.session.commit()

main()
main()

with app.app_context():
    cards = ServiceMachineCard.query.filter_by(page='services').all()
    titles = [c.title for c in cards]
    assert len(titles) == len(set(titles)) == len(NEW) + 3
    by_title = {c.title: c for c in cards}
    assert by_title['Harris PH3015 6000W'].section_title == SHEET
    assert by_title['Вакуумен подемник LS3015 (300 кг)'].specs_text == 'Товароносимост: 300 кг'
    assert by_title['STAR KJR 16'].specs_text.count('Обороти на шпиндела') == 1
    assert 'Ø' not in by_title['STAR SV-20R'].specs_text and '205 мм' in by_title['STAR SV-20R'].specs_text
    assert [m.name for m in Machine.query.all()] == ['STAR SV-20R']
print('OK')
