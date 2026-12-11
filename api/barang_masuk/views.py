import datetime
import random
import string
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status
from django.db import connection, transaction

def generate_po_key():
    now = datetime.datetime.now()
    tahun = now.strftime('%Y%m')
    with connection.cursor() as cursor:
        cursor.execute("SELECT max(id_po1) as kodeTerbesar FROM po1 WHERE LENGTH(id_po1) = 10")
        row = cursor.fetchone()
        kode_bar = row[0] if row and row[0] else None
        if kode_bar and len(kode_bar) == 10:
            try:
                urutan = int(kode_bar[0:4]) + 1
            except ValueError:
                urutan = 1
        else:
            urutan = 1
        return f"{urutan:04d}{tahun}"

def generate_po2_key():
    now = datetime.datetime.now()
    rand_str = ''.join(random.choices(string.ascii_uppercase + string.digits, k=4))
    return f"PO2{now.month}{now.year}{rand_str}"

@api_view(['GET'])
def get_barang_masuk_list(request):
    """
    Mengambil list Barang Masuk (po1 + join tb_supp & tb_user)
    Mendukung filter: tgl, tgl2, supplier, search, status_bayar (belum_lunas, lunas, all)
    Default sorting: transaksi Belum Lunas di atas, urut tanggal terbaru
    """
    try:
        tgl_mulai = request.GET.get('tgl', '').strip()
        tgl_sampai = request.GET.get('tgl2', '').strip()
        supplier_input = request.GET.get('supplier', '').strip()
        search_val = request.GET.get('search', '').strip()
        status_bayar = request.GET.get('status_bayar', 'belum_lunas').strip().lower()

        where_clauses = ["(s.jenis = 'Supplier' OR s.jenis IS NULL)"]
        params = []

        if tgl_mulai:
            where_clauses.append("p.tgl_po >= %s")
            params.append(tgl_mulai)
        if tgl_sampai:
            where_clauses.append("p.tgl_po <= %s")
            params.append(tgl_sampai)

        if status_bayar == 'lunas':
            where_clauses.append("(p.hutang <= 0 OR p.hutang IS NULL)")
        elif status_bayar == 'all':
            pass
        else:  # default 'belum_lunas'
            where_clauses.append("p.hutang > 0")

        if supplier_input:
            where_clauses.append("(p.id_supplier = %s OR s.nm_supp LIKE %s)")
            params.extend([supplier_input, f"%{supplier_input}%"])

        if search_val:
            search_conds = [
                "p.id_po1 LIKE %s",
                "s.nm_supp LIKE %s",
                "u.nm_user LIKE %s"
            ]
            params.extend([f"%{search_val}%", f"%{search_val}%", f"%{search_val}%"])
            
            numeric_val = ''.join(c for c in search_val if c.isdigit() or c == '.')
            if numeric_val:
                search_conds.append("CAST(p.net_total AS CHAR) LIKE %s")
                search_conds.append("CAST(p.hutang AS CHAR) LIKE %s")
                params.extend([f"%{numeric_val}%", f"%{numeric_val}%"])
            
            where_clauses.append("(" + " OR ".join(search_conds) + ")")

        where_str = " WHERE " + " AND ".join(where_clauses) if where_clauses else ""
        
        # Urutan: tgl_po desc, id_po1 desc -- sesuai stock_in.php: order by p.tgl_po desc, p.id_po1 desc
        order_str = " ORDER BY p.tgl_po DESC, p.id_po1 DESC"

        with connection.cursor() as cursor:
            # Query PO1 list
            sql_po = f"""
                SELECT p.id_po1, p.tgl_po, p.id_supplier, p.disc_nominal, p.disc_persen, p.ppn_persen,
                       p.net_total, p.dibuat_oleh, p.dibuat_tgl, p.status, p.ket, p.hutang, p.sudah_bayar,
                       s.nm_supp, COALESCE(u.nm_user, p.dibuat_oleh) as nm_user
                FROM po1 p
                LEFT JOIN tb_supp s ON p.id_supplier = s.id_supp
                LEFT JOIN tb_user u ON p.dibuat_oleh = u.id_user
                {where_str}
                {order_str}
            """
            cursor.execute(sql_po, params)
            columns = [col[0] for col in cursor.description]
            po_list = [dict(zip(columns, row)) for row in cursor.fetchall()]

            if po_list:
                po_ids = [item['id_po1'] for item in po_list]
                placeholders = ','.join(['%s'] * len(po_ids))

                # Query detail items for summary (termasuk id_bahan, id_po2, disc)
                sql_items = f"""
                    SELECT o.id_po1, o.qty,
                           COALESCE(NULLIF(TRIM(p.nm_product), ''), NULLIF(TRIM(o.id_bahan), ''), 'Barang') as nm_product,
                           o.harga, o.total, o.id_bahan, o.disc_nominal, o.disc_persen, o.id_po2
                    FROM po2 o
                    LEFT JOIN tb_product p ON TRIM(o.id_bahan) = TRIM(p.id_product)
                    WHERE o.id_po1 IN ({placeholders})
                """
                cursor.execute(sql_items, po_ids)
                items_rows = cursor.fetchall()
                
                items_by_po = {}
                for r in items_rows:
                    pid, qty, nm_product, harga, total, id_bahan, disc_nominal, disc_persen, id_po2 = r
                    if pid not in items_by_po:
                        items_by_po[pid] = []
                    items_by_po[pid].append({
                        'id_po2': str(id_po2 or '').strip(),
                        'id_bahan': str(id_bahan or '').strip(),
                        'nm_product': nm_product or id_bahan or '',
                        'qty': float(qty) if qty else 0,
                        'harga': float(harga) if harga else 0,
                        'total': float(total) if total else 0,
                        'disc_nominal': float(disc_nominal) if disc_nominal else 0,
                        'disc_persen': float(disc_persen) if disc_persen else 0,
                    })

                # Query payment history (table asp)
                sql_payments = f"""
                    SELECT id_as, id_po1, sudah_bayar, tgl_bayar, ket
                    FROM asp
                    WHERE id_po1 IN ({placeholders})
                    ORDER BY tgl_bayar ASC, id_as ASC
                """
                cursor.execute(sql_payments, po_ids)
                payment_rows = cursor.fetchall()

                payments_by_po = {}
                for pr in payment_rows:
                    id_as, pid, sb, tgl_b, ket = pr
                    if pid not in payments_by_po:
                        payments_by_po[pid] = []
                    payments_by_po[pid].append({
                        'id_as': id_as,
                        'sudah_bayar': float(sb) if sb else 0,
                        'tgl_bayar': str(tgl_b) if tgl_b else '',
                        'ket': ket or ''
                    })

                # Attach items summary and payment history
                for po in po_list:
                    pid = po['id_po1']
                    po['items'] = items_by_po.get(pid, [])
                    po['payments'] = payments_by_po.get(pid, [])
                    # convert numeric types
                    po['net_total'] = float(po['net_total']) if po['net_total'] is not None else 0.0
                    po['sudah_bayar'] = float(po['sudah_bayar']) if po['sudah_bayar'] is not None else 0.0
                    po['hutang'] = float(po['hutang']) if po['hutang'] is not None else 0.0
                    po['tgl_po'] = str(po['tgl_po']) if po['tgl_po'] else ''
            else:
                po_list = []

            # Query Supplier List
            cursor.execute("SELECT id_supp, nm_supp FROM tb_supp WHERE jenis = 'Supplier' AND nm_supp <> 'Terhapus' ORDER BY nm_supp ASC")
            supp_cols = [col[0] for col in cursor.description]
            suppliers = [dict(zip(supp_cols, row)) for row in cursor.fetchall()]

            # Query Product List
            cursor.execute("SELECT id_product, nm_product, price, qty FROM tb_product ORDER BY nm_product ASC")
            prod_cols = [col[0] for col in cursor.description]
            products = [dict(zip(prod_cols, row)) for row in cursor.fetchall()]

        return Response({
            'status': True,
            'data': po_list,
            'suppliers': suppliers,
            'products': products
        }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({
            'status': False,
            'message': f'Gagal mengambil data Barang Masuk: {str(e)}'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

@api_view(['GET'])
def get_barang_masuk_detail(request):
    """
    Mengambil detail 1 transaksi PO1 beserta items po2 dan riwayat bayar asp
    """
    try:
        id_po = request.GET.get('id_po', '').strip()
        if not id_po:
            return Response({'status': False, 'message': 'ID PO wajib diisi.'}, status=status.HTTP_400_BAD_REQUEST)

        with connection.cursor() as cursor:
            # Query PO1 Header
            cursor.execute("""
                SELECT p.id_po1, p.tgl_po, p.id_supplier, p.disc_nominal, p.disc_persen, p.ppn_persen,
                       p.net_total, p.dibuat_oleh, p.dibuat_tgl, p.status, p.ket, p.hutang, p.sudah_bayar,
                       s.nm_supp, s.hp, s.email, COALESCE(u.nm_user, p.dibuat_oleh) as nm_user
                FROM po1 p
                LEFT JOIN tb_supp s ON p.id_supplier = s.id_supp
                LEFT JOIN tb_user u ON p.dibuat_oleh = u.id_user
                WHERE p.id_po1 = %s
            """, [id_po])
            row = cursor.fetchone()
            if not row:
                return Response({'status': False, 'message': 'Transaksi tidak ditemukan.'}, status=status.HTTP_404_NOT_FOUND)

            columns = [col[0] for col in cursor.description]
            po_header = dict(zip(columns, row))
            po_header['net_total'] = float(po_header['net_total']) if po_header['net_total'] else 0.0
            po_header['sudah_bayar'] = float(po_header['sudah_bayar']) if po_header['sudah_bayar'] else 0.0
            po_header['hutang'] = float(po_header['hutang']) if po_header['hutang'] else 0.0
            po_header['disc_nominal'] = float(po_header['disc_nominal']) if po_header['disc_nominal'] else 0.0
            po_header['disc_persen'] = float(po_header['disc_persen']) if po_header['disc_persen'] else 0.0
            po_header['tgl_po'] = str(po_header['tgl_po']) if po_header['tgl_po'] else ''

            # Query Detail Items po2
            cursor.execute("""
                SELECT r.id_po2, r.id_po1, r.id_bahan, r.qty, r.harga, r.total, r.disc_nominal, r.disc_persen,
                       COALESCE(NULLIF(TRIM(p.nm_product), ''), NULLIF(TRIM(r.id_bahan), ''), 'Barang') as nm_product
                FROM po2 r
                LEFT JOIN tb_product p ON TRIM(r.id_bahan) = TRIM(p.id_product)
                WHERE r.id_po1 = %s
            """, [id_po])
            item_cols = [col[0] for col in cursor.description]
            items = []
            for item_row in cursor.fetchall():
                d_item = dict(zip(item_cols, item_row))
                d_item['qty'] = float(d_item['qty']) if d_item['qty'] else 0.0
                d_item['harga'] = float(d_item['harga']) if d_item['harga'] else 0.0
                d_item['total'] = float(d_item['total']) if d_item['total'] else 0.0
                d_item['disc_nominal'] = float(d_item['disc_nominal']) if d_item['disc_nominal'] else 0.0
                d_item['disc_persen'] = float(d_item['disc_persen']) if d_item['disc_persen'] else 0.0
                items.append(d_item)

            # Query Payment History asp
            cursor.execute("""
                SELECT id_as, id_po1, id_supp, tgl_bayar, sudah_bayar, ket, dibuat_oleh, dibuat_tgl
                FROM asp
                WHERE id_po1 = %s
                ORDER BY tgl_bayar ASC, id_as ASC
            """, [id_po])
            pay_cols = [col[0] for col in cursor.description]
            payments = []
            for pay_row in cursor.fetchall():
                p_item = dict(zip(pay_cols, pay_row))
                p_item['sudah_bayar'] = float(p_item['sudah_bayar']) if p_item['sudah_bayar'] else 0.0
                p_item['tgl_bayar'] = str(p_item['tgl_bayar']) if p_item['tgl_bayar'] else ''
                payments.append(p_item)

        return Response({
            'status': True,
            'header': po_header,
            'items': items,
            'payments': payments
        }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({
            'status': False,
            'message': f'Gagal mengambil detail transaksi: {str(e)}'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

@api_view(['POST'])
def save_barang_masuk(request):
    """
    Tambah Baru (Insert) atau Edit (Update) Transaksi Purchase Order / Barang Masuk
    Sesuai input_po.php
    """
    try:
        data = request.data
        id_po1 = data.get('id_po1', 'new').strip()
        tgl_po = data.get('tgl_po') or datetime.date.today().strftime('%Y-%m-%d')
        id_supplier = data.get('id_supplier', '').strip()
        disc_nominal = float(data.get('disc_nominal', 0) or 0)
        disc_persen = float(data.get('disc_persen', 0) or 0)
        ppn_persen = float(data.get('ppn_persen', 10) or 0)
        ket = data.get('ket', '').strip()
        user = data.get('user', 'admin').strip()
        items = data.get('items', [])

        if not id_supplier:
            return Response({'status': False, 'message': 'Supplier wajib dipilih.'}, status=status.HTTP_400_BAD_REQUEST)
        if not items:
            return Response({'status': False, 'message': 'Pilih minimal 1 barang.'}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            with connection.cursor() as cursor:
                # 1. Validasi & resolusi id_bahan untuk setiap item
                processed_items = []
                subtotal = 0.0
                for it in items:
                    id_po2 = str(it.get('id_po2', '') or '').strip()
                    id_bahan = str(it.get('id_bahan', '') or '').strip()
                    nm_product = str(it.get('nm_product', '') or '').strip()
                    qty = float(it.get('qty', 0) or 0)
                    harga = float(it.get('harga', 0) or 0)
                    d_nom = float(it.get('disc_nominal', 0) or 0)
                    d_prc = float(it.get('disc_persen', 0) or 0)

                    # Jika id_bahan kosong, coba resolusi dari nm_product di tb_product
                    if not id_bahan and nm_product:
                        cursor.execute("SELECT id_product FROM tb_product WHERE nm_product = %s OR TRIM(nm_product) = %s LIMIT 1", [nm_product, nm_product])
                        p_row = cursor.fetchone()
                        if p_row and p_row[0]:
                            id_bahan = str(p_row[0]).strip()
                        else:
                            cursor.execute("SELECT id_product FROM tb_product WHERE LOWER(TRIM(nm_product)) = LOWER(TRIM(%s)) LIMIT 1", [nm_product])
                            p_row2 = cursor.fetchone()
                            if p_row2 and p_row2[0]:
                                id_bahan = str(p_row2[0]).strip()

                    # Jika id_bahan masih kosong tapi id_po2 ada, ambil dari database po2
                    if not id_bahan and id_po2:
                        cursor.execute("SELECT id_bahan FROM po2 WHERE id_po2 = %s LIMIT 1", [id_po2])
                        b_row = cursor.fetchone()
                        if b_row and b_row[0]:
                            id_bahan = str(b_row[0]).strip()

                    # Jika masih kosong pada mode edit, coba ambil dari item po2 lama dengan nama yang sama
                    if not id_bahan and id_po1 != 'new' and id_po1:
                        cursor.execute("""
                            SELECT r.id_bahan
                            FROM po2 r
                            JOIN tb_product p ON TRIM(r.id_bahan) = TRIM(p.id_product)
                            WHERE r.id_po1 = %s AND (p.nm_product = %s OR TRIM(p.nm_product) = %s)
                            LIMIT 1
                        """, [id_po1, nm_product, nm_product])
                        m_row = cursor.fetchone()
                        if m_row and m_row[0]:
                            id_bahan = str(m_row[0]).strip()

                    # Jika id_bahan tetap kosong, tolak transaksi agar tidak merusak data kolom id_bahan
                    if not id_bahan:
                        return Response({
                            'status': False,
                            'message': f"ID Bahan / Produk tidak valid atau tidak ditemukan untuk barang '{nm_product or 'Tanpa Nama'}'. Transaksi dibatalkan."
                        }, status=status.HTTP_400_BAD_REQUEST)

                    item_total = (harga * qty) - (d_nom * qty) - (qty * harga * (d_prc / 100.0))
                    if item_total < 0:
                        item_total = 0.0

                    subtotal += item_total
                    processed_items.append({
                        'id_po2': id_po2,
                        'id_bahan': id_bahan,
                        'nm_product': nm_product,
                        'qty': qty,
                        'harga': harga,
                        'disc_nominal': d_nom,
                        'disc_persen': d_prc,
                        'total': item_total
                    })

                net_total = subtotal - disc_nominal - (subtotal * (disc_persen / 100.0))
                if net_total < 0:
                    net_total = 0.0

                if id_po1 == 'new' or not id_po1:
                    # ==========================================
                    # TAMBAH BARU (INSERT)
                    # ==========================================
                    new_po_id = generate_po_key()
                    
                    cursor.execute("""
                        INSERT INTO po1 (id_po1, tgl_po, id_supplier, disc_nominal, disc_persen, ppn_persen, net_total,
                                         dibuat_oleh, dibuat_tgl, ket, hutang, sudah_bayar, status)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """, [new_po_id, tgl_po, id_supplier, disc_nominal, disc_persen, ppn_persen, net_total,
                          user, datetime.date.today().strftime('%Y-%m-%d'), ket, net_total, 0, 'new'])

                    # Initial record di table asp
                    cursor.execute("""
                        INSERT INTO asp (id_po1, id_supp, tgl_bayar, sudah_bayar, ket, dibuat_oleh, dibuat_tgl)
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """, [new_po_id, id_supplier, datetime.date.today().strftime('%Y-%m-%d'), 0, '', user, datetime.date.today().strftime('%Y-%m-%d')])

                    # Insert detail po2 & update penambahan stok barang
                    for p_item in processed_items:
                        po2_id = generate_po2_key()
                        cursor.execute("""
                            INSERT INTO po2 (id_po2, id_po1, id_bahan, qty, harga, total, disc_nominal, disc_persen)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        """, [po2_id, new_po_id, p_item['id_bahan'], p_item['qty'], p_item['harga'], p_item['total'], p_item['disc_nominal'], p_item['disc_persen']])

                        # Tambah stok barang masuk ke tb_product
                        cursor.execute("""
                            UPDATE tb_product SET qty = qty + %s WHERE id_product = %s
                        """, [p_item['qty'], p_item['id_bahan']])

                    target_po_id = new_po_id
                    msg = "Transaksi Barang Masuk Berhasil Disimpan"
                else:
                    # ==========================================
                    # EDIT DATA (UPDATE)
                    # Tidak menghapus seluruh po2, melainkan UPDATE item existing,
                    # INSERT item baru, dan DELETE hanya item yang dibatalkan.
                    # Stok tb_product diupdate akurat (penambahan / pengurangan barang).
                    # ==========================================
                    cursor.execute("""
                        SELECT id_po2, id_bahan, qty, harga, total, disc_nominal, disc_persen
                        FROM po2
                        WHERE id_po1 = %s
                    """, [id_po1])
                    old_rows = cursor.fetchall()

                    old_items = []
                    old_by_id_po2 = {}
                    old_by_id_bahan = {}
                    for r in old_rows:
                        item_dict = {
                            'id_po2': str(r[0] or '').strip(),
                            'id_bahan': str(r[1] or '').strip(),
                            'qty': float(r[2] or 0),
                            'harga': float(r[3] or 0),
                            'total': float(r[4] or 0),
                            'disc_nominal': float(r[5] or 0),
                            'disc_persen': float(r[6] or 0),
                            'matched': False
                        }
                        old_items.append(item_dict)
                        old_by_id_po2[item_dict['id_po2']] = item_dict
                        b_id = item_dict['id_bahan']
                        if b_id:
                            if b_id not in old_by_id_bahan:
                                old_by_id_bahan[b_id] = []
                            old_by_id_bahan[b_id].append(item_dict)

                    # Update item existing atau Insert item baru
                    for p_item in processed_items:
                        matched_old = None

                        # 1. Coba cocokkan via id_po2
                        if p_item['id_po2'] and p_item['id_po2'] in old_by_id_po2:
                            candidate = old_by_id_po2[p_item['id_po2']]
                            if not candidate['matched']:
                                matched_old = candidate

                        # 2. Coba cocokkan via id_bahan
                        if not matched_old and p_item['id_bahan'] in old_by_id_bahan:
                            for candidate in old_by_id_bahan[p_item['id_bahan']]:
                                if not candidate['matched']:
                                    matched_old = candidate
                                    break

                        # 3. Fallback: jika ada item lama yang id_bahan nya sempat kosong/rusak, cocokkan yang pertama belum matched
                        if not matched_old:
                            for candidate in old_items:
                                if not candidate['matched'] and (not candidate['id_bahan'] or candidate['id_bahan'] == ''):
                                    matched_old = candidate
                                    break

                        if matched_old:
                            # UPDATE item lama di po2
                            matched_old['matched'] = True
                            target_id_po2 = matched_old['id_po2']
                            old_qty = matched_old['qty']
                            new_qty = p_item['qty']
                            diff_qty = new_qty - old_qty

                            # Update nilai kolom po2 (nilai kolom id_bahan diupdate dengan benar)
                            cursor.execute("""
                                UPDATE po2
                                SET id_bahan = %s, qty = %s, harga = %s, total = %s, disc_nominal = %s, disc_persen = %s
                                WHERE id_po2 = %s
                            """, [p_item['id_bahan'], new_qty, p_item['harga'], p_item['total'], p_item['disc_nominal'], p_item['disc_persen'], target_id_po2])

                            # Update penambahan / pengurangan stok barang
                            if diff_qty != 0:
                                cursor.execute("""
                                    UPDATE tb_product
                                    SET qty = qty + %s
                                    WHERE id_product = %s
                                """, [diff_qty, p_item['id_bahan']])

                        else:
                            # INSERT item baru ke po2
                            po2_id = generate_po2_key()
                            cursor.execute("""
                                INSERT INTO po2 (id_po2, id_po1, id_bahan, qty, harga, total, disc_nominal, disc_persen)
                                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                            """, [po2_id, id_po1, p_item['id_bahan'], p_item['qty'], p_item['harga'], p_item['total'], p_item['disc_nominal'], p_item['disc_persen']])

                            # Tambah stok untuk barang baru
                            cursor.execute("""
                                UPDATE tb_product
                                SET qty = qty + %s
                                WHERE id_product = %s
                            """, [p_item['qty'], p_item['id_bahan']])

                    # Item lama yang tidak ada dalam daftar kiriman dianggap dihapus / dibatalkan
                    for old_item in old_items:
                        if not old_item['matched']:
                            # Kurangi stok barang karena barang dibatalkan
                            if old_item['id_bahan']:
                                cursor.execute("""
                                    UPDATE tb_product
                                    SET qty = qty - %s
                                    WHERE id_product = %s
                                """, [old_item['qty'], old_item['id_bahan']])

                            # Hapus baris po2 yang dibatalkan
                            cursor.execute("DELETE FROM po2 WHERE id_po2 = %s", [old_item['id_po2']])

                    # Update Header PO1
                    cursor.execute("SELECT COALESCE(sudah_bayar, 0) FROM po1 WHERE id_po1 = %s", [id_po1])
                    r_sb = cursor.fetchone()
                    sudah_bayar_existing = float(r_sb[0]) if r_sb else 0.0
                    new_hutang = net_total - sudah_bayar_existing
                    if new_hutang < 0:
                        new_hutang = 0.0

                    cursor.execute("""
                        UPDATE po1
                        SET tgl_po = %s, id_supplier = %s, disc_nominal = %s, disc_persen = %s, ppn_persen = %s,
                            net_total = %s, hutang = %s, diubah_tgl = %s, status = 'edited', ket = %s
                        WHERE id_po1 = %s
                    """, [tgl_po, id_supplier, disc_nominal, disc_persen, ppn_persen, net_total, new_hutang,
                          datetime.date.today().strftime('%Y-%m-%d'), ket, id_po1])

                    target_po_id = id_po1
                    msg = "Perubahan Transaksi Barang Masuk Berhasil Disimpan"

        return Response({
            'status': True,
            'message': msg,
            'id_po1': target_po_id
        }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({
            'status': False,
            'message': f'ERROR : Simpan Barang Masuk Gagal ({str(e)})'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

@api_view(['POST'])
def delete_barang_masuk(request):
    """
    Hapus Transaksi Purchase Order
    Mengurangi stok barang di tb_product, serta menghapus data po2, asp, dan po1
    """
    try:
        data = request.data
        id_po1 = data.get('id_po1', '').strip()
        if not id_po1:
            return Response({'status': False, 'message': 'ID PO wajib diisi.'}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            with connection.cursor() as cursor:
                # Ambil item po2 untuk kurangi stok
                cursor.execute("SELECT id_bahan, qty, flag FROM po2 WHERE id_po1 = %s", [id_po1])
                rows = cursor.fetchall()
                for row in rows:
                    id_bahan, qty, flag = row
                    if str(flag) != '2':
                        cursor.execute("UPDATE tb_product SET qty = qty - %s WHERE id_product = %s", [qty, id_bahan])

                cursor.execute("DELETE FROM po2 WHERE id_po1 = %s", [id_po1])
                cursor.execute("DELETE FROM asp WHERE id_po1 = %s", [id_po1])
                cursor.execute("DELETE FROM po1 WHERE id_po1 = %s", [id_po1])

        return Response({
            'status': True,
            'message': 'Delete Data Success'
        }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({
            'status': False,
            'message': f'ERROR : Delete PO Failed ({str(e)})'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

@api_view(['POST'])
def bayar_hutang(request):
    """
    Modul Pembayaran Hutang (Single & Multi/Berkelompok)
    Mendukung pembayaran per-PO secara individual maupun alokasi sekuensial.
    Sesuai save_bayar pada stock_in.php
    """
    try:
        data = request.data
        payments_list = data.get('payments', [])
        po_ids = data.get('po_ids', [])
        tgl_bayar = data.get('tgl_bayar') or datetime.date.today().strftime('%Y-%m-%d')
        ket = data.get('ket', '').strip()
        user = data.get('user', 'admin').strip()

        with transaction.atomic():
            with connection.cursor() as cursor:
                if payments_list:
                    # Pembayaran individual per PO
                    total_processed = 0
                    for pay_item in payments_list:
                        pid = str(pay_item.get('id_po1', '')).strip()
                        supp_id = str(pay_item.get('id_supplier', '')).strip()
                        nom = float(pay_item.get('nominal_bayar', 0) or 0)

                        if pid and nom > 0:
                            # Jika id_supplier tidak dikirim dari frontend, query dari po1
                            if not supp_id:
                                cursor.execute("SELECT id_supplier FROM po1 WHERE id_po1 = %s", [pid])
                                r_s = cursor.fetchone()
                                supp_id = r_s[0] if r_s else ''

                            # UPDATE po1 (sesuai stock_in.php)
                            cursor.execute("""
                                UPDATE po1
                                SET hutang = hutang - %s, sudah_bayar = sudah_bayar + %s
                                WHERE id_po1 = %s
                            """, [nom, nom, pid])

                            # INSERT asp (sesuai stock_in.php)
                            cursor.execute("""
                                INSERT INTO asp (id_po1, id_supp, tgl_bayar, sudah_bayar, ket, dibuat_oleh, dibuat_tgl)
                                VALUES (%s, %s, %s, %s, %s, %s, %s)
                            """, [pid, supp_id, tgl_bayar, nom, ket, user, datetime.date.today().strftime('%Y-%m-%d')])
                            
                            total_processed += 1

                    if total_processed == 0:
                        return Response({'status': False, 'message': 'Masukkan nominal pembayaran minimal untuk 1 transaksi.'}, status=status.HTTP_400_BAD_REQUEST)

                elif po_ids:
                    nominal_bayar = float(data.get('nominal_bayar', 0) or 0)
                    if nominal_bayar <= 0:
                        return Response({'status': False, 'message': 'Nominal pembayaran harus lebih dari 0.'}, status=status.HTTP_400_BAD_REQUEST)

                    remaining_bayar = nominal_bayar
                    placeholders = ','.join(['%s'] * len(po_ids))
                    cursor.execute(f"""
                        SELECT id_po1, id_supplier, hutang, sudah_bayar
                        FROM po1
                        WHERE id_po1 IN ({placeholders})
                        ORDER BY (CASE WHEN hutang > 0 THEN 0 ELSE 1 END) ASC, tgl_po ASC, id_po1 ASC
                    """, po_ids)
                    po_rows = cursor.fetchall()

                    for row in po_rows:
                        if remaining_bayar <= 0:
                            break

                        pid, supp_id, hutang, s_bayar = row
                        hutang = float(hutang) if hutang else 0.0
                        s_bayar = float(s_bayar) if s_bayar else 0.0

                        if hutang <= 0:
                            continue

                        pay_amount = min(remaining_bayar, hutang)
                        new_hutang = hutang - pay_amount
                        new_sudah_bayar = s_bayar + pay_amount

                        cursor.execute("""
                            UPDATE po1
                            SET hutang = %s, sudah_bayar = %s
                            WHERE id_po1 = %s
                        """, [new_hutang, new_sudah_bayar, pid])

                        cursor.execute("""
                            INSERT INTO asp (id_po1, id_supp, tgl_bayar, sudah_bayar, ket, dibuat_oleh, dibuat_tgl)
                            VALUES (%s, %s, %s, %s, %s, %s, %s)
                        """, [pid, supp_id, tgl_bayar, pay_amount, ket, user, datetime.date.today().strftime('%Y-%m-%d')])

                        remaining_bayar -= pay_amount
                else:
                    return Response({'status': False, 'message': 'Pilih minimal 1 transaksi untuk dibayar.'}, status=status.HTTP_400_BAD_REQUEST)

        return Response({
            'status': True,
            'message': 'Pembayaran berhasil disimpan.'
        }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({
            'status': False,
            'message': f'Gagal memproses pembayaran: {str(e)}'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

@api_view(['POST'])
def delete_bayar_hutang(request):
    """
    Hapus 1 riwayat pembayaran asp
    """
    try:
        data = request.data
        id_as = data.get('id_as')
        id_po1 = data.get('id_po1')
        sudah_bayar = float(data.get('sudah_bayar', 0) or 0)

        if not id_as or not id_po1:
            return Response({'status': False, 'message': 'ID riwayat bayar & ID PO wajib diisi.'}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("""
                    UPDATE po1
                    SET hutang = hutang + %s, sudah_bayar = sudah_bayar - %s
                    WHERE id_po1 = %s
                """, [sudah_bayar, sudah_bayar, id_po1])

                cursor.execute("DELETE FROM asp WHERE id_as = %s", [id_as])

        return Response({
            'status': True,
            'message': 'Hapus pembayaran berhasil.'
        }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({
            'status': False,
            'message': f'Gagal menghapus pembayaran: {str(e)}'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

@api_view(['GET'])
def generate_po_number(request):
    """
    Endpoint pendukung untuk meng-generate No Transaksi PO baru
    """
    try:
        new_id = generate_po_key()
        return Response({'status': True, 'id_po1': new_id}, status=status.HTTP_200_OK)
    except Exception as e:
        return Response({'status': False, 'message': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
