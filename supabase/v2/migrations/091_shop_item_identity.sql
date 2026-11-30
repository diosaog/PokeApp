-- A purchase delivers the item named in the catalog: Lupa is Wide Lens,
-- Baya Ziuela is Lum Berry, and Baya Atania is Chesto Berry.
-- Historical delivery receipts and purchases remain immutable.
begin;

update public.shop_items
set image_key = 'wide-lens',
    description = 'Aumenta la precision de los movimientos un 10%.'
where code = 'lupa';

update public.shop_items
set image_key = 'lum-berry',
    description = 'Cura cualquier problema de estado y confusion.'
where code = 'baya_ziuela';

update public.shop_items
set image_key = 'chesto-berry',
    description = 'Cura sueno.'
where code = 'baya_atania';

commit;
