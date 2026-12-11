import datetime
import random
import string
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status
from django.db import connection, transaction

def generate_so_key():
    now = datetime.datetime.now()
    tahun = now.strftime('%y%m')  # e.g., 2609
    with connection.cursor() as cursor:
        cursor.execute("SELECT max(id_so1) as kodeTerbesar FROM so1 WHERE id_so1 LIKE %s", [f"%{tahun}"])
        row = cursor.fetchone()
        kode_bar = row[0] if row and row[0] else None
        if kode_bar and len(kode_bar) >= 10:
            try:
                urutan = int(kode_bar[0:6]) + 1
            except ValueError:
                urutan = 1
        else:
            urutan = 1
        return f"{urutan:06d}{tahun}"

def generate_so2_key():
    now = datetime.datetime.now()
    rand_str = ''.join(random.choices(string.ascii_uppercase + string.digits, k=4))
    return f"SO2{now.month}{now.year}{rand_str}"

@api_view(['GET'])
def get_barang_keluar_list(request):
    """
    Mengambil list Barang Keluar (so1 + join tb_supp & tb_user)
    Mendukung filter: tgl, tgl2, customer, search, status_bayar (belum_lunas, lunas, all)
    Default sorting: transaksi Belum Lunas di atas, urut tanggal terbaru
    """
    try:
        tgl_mulai = request.GET.get('tgl', '').strip()
        tgl_sampai = request.GET.get('tgl2', '').strip()
        customer_input = request.GET.get('customer', '').strip()
        search_val = request.GET.get('search', '').strip()
        status_bayar = request.GET.get('status_bayar', 'belum_lunas').strip().lower()

        # Selalu exclude transaksi yang sudah dihapus (status = 4) -- sesuai stock_out.php: p.status <> '4'
        where_clauses = ["p.status <> '4'"]
        params = []

        if tgl_mulai:
            where_clauses.append("p.tgl_so >= %s")
            params.append(tgl_mulai)
        if tgl_sampai:
            where_clauses.append("p.tgl_so <= %s")
            params.append(tgl_sampai)

        if status_bayar == 'lunas':
            where_clauses.append("(p.hutang <= 0 OR p.hutang IS NULL)")
        elif status_bayar == 'all':
            pass
        else:  # default 'belum_lunas'
            where_clauses.append("p.hutang > 0")

        if customer_input:
            # Jika ada filter customer, tampilkan semua transaksi customer tsb (sesuai PHP: $filter3 = "" saat customer diisi)
            where_clauses.append("(p.id_customer = %s OR s.nm_supp LIKE %s)")
            params.extend([customer_input, f"%{customer_input}%"])
        else:
            # Default: hanya tampilkan transaksi yang belum di-transfer (transfer_ke = '') -- sesuai PHP: $filter3
            where_clauses.append("(p.transfer_ke = '' OR p.transfer_ke IS NULL)")

        if search_val:
            search_conds = [
                "p.id_so1 LIKE %s",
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
        
        # Urutan: tgl_so desc, id_so1 desc -- sesuai stock_out.php: order by p.tgl_so desc, p.id_so1 desc
        order_str = " ORDER BY p.tgl_so DESC, p.id_so1 DESC"

        with connection.cursor() as cursor:
            # Query SO1 list
            sql_so = f"""
                SELECT p.id_so1, p.tgl_so, p.id_customer, p.disc_nominal, p.disc_persen, p.ppn_persen,
                       p.net_total, p.dibuat_oleh, p.dibuat_tgl, p.status, p.ket, p.hutang, p.sudah_bayar,
                       p.ongkir, p.tempo, p.tgl_tempo, p.via,
                       s.nm_supp as nm_customer, COALESCE(u.nm_user, p.dibuat_oleh) as nm_user
                FROM so1 p
                LEFT JOIN tb_supp s ON p.id_customer = s.id_supp
                LEFT JOIN tb_user u ON p.dibuat_oleh = u.id_user
                {where_str}
                {order_str}
            """
            cursor.execute(sql_so, params)
            columns = [col[0] for col in cursor.description]
            so_list = [dict(zip(columns, row)) for row in cursor.fetchall()]

            if so_list:
                so_ids = [item['id_so1'] for item in so_list]
                placeholders = ','.join(['%s'] * len(so_ids))

                # Query detail items for summary
                sql_items = f"""
                    SELECT o.id_so1, o.qty, COALESCE(NULLIF(TRIM(p.nm_product), ''), o.id_bahan) as nm_product, o.harga, o.total, o.id_bahan
                    FROM so2 o
                    LEFT JOIN tb_product p ON TRIM(o.id_bahan) = TRIM(p.id_product)
                    WHERE o.id_so1 IN ({placeholders})
                """
                cursor.execute(sql_items, so_ids)
                items_rows = cursor.fetchall()
                
                items_by_so = {}
                for r in items_rows:
                    pid, qty, nm_product, harga, total, id_bahan = r
                    if pid not in items_by_so:
                        items_by_so[pid] = []
                    items_by_so[pid].append({
                        'qty': float(qty) if qty else 0,
                        'nm_product': nm_product or id_bahan or '',
                        'nm_bahan': nm_product or id_bahan or '',
                        'id_bahan': id_bahan or '',
                        'harga': float(harga) if harga else 0,
                        'total': float(total) if total else 0
                    })

                # Query payment history (table ar)
                sql_payments = f"""
                    SELECT id_ar as id_as, id_ar, id_so1, sudah_bayar, tgl_bayar, ket
                    FROM ar
                    WHERE id_so1 IN ({placeholders}) AND sudah_bayar > 0
                    ORDER BY tgl_bayar ASC, id_ar ASC
                """
                cursor.execute(sql_payments, so_ids)
                payment_rows = cursor.fetchall()

                payments_by_so = {}
                for pr in payment_rows:
                    id_as, id_ar, pid, sb, tgl_b, ket = pr
                    if pid not in payments_by_so:
                        payments_by_so[pid] = []
                    payments_by_so[pid].append({
                        'id_as': id_as,
                        'id_ar': id_ar,
                        'sudah_bayar': float(sb) if sb else 0,
                        'tgl_bayar': str(tgl_b) if tgl_b else '',
                        'ket': ket or ''
                    })

                # Attach items summary and payment history
                for so in so_list:
                    pid = so['id_so1']
                    so['items'] = items_by_so.get(pid, [])
                    so['payments'] = payments_by_so.get(pid, [])
                    # convert numeric types
                    so['net_total'] = float(so['net_total']) if so['net_total'] is not None else 0.0
                    so['sudah_bayar'] = float(so['sudah_bayar']) if so['sudah_bayar'] is not None else 0.0
                    so['hutang'] = float(so['hutang']) if so['hutang'] is not None else 0.0
                    so['tgl_so'] = str(so['tgl_so']) if so['tgl_so'] else ''

                    # Fallback jika payments kosong tapi sudah_bayar > 0
                    if not so['payments'] and so['sudah_bayar'] > 0:
                        so['payments'] = [{
                            'id_as': 0,
                            'id_ar': 0,
                            'sudah_bayar': so['sudah_bayar'],
                            'tgl_bayar': so['tgl_so'],
                            'ket': 'Pembayaran Lunas / Tunai'
                        }]
            else:
                so_list = []

            # Query Customer List (Customer only)
            cursor.execute("SELECT id_supp, nm_supp, ecer, jenis FROM tb_supp WHERE (jenis = 'Customer' OR jenis IS NULL OR jenis = '') AND nm_supp <> 'Terhapus' ORDER BY nm_supp ASC")
            supp_cols = [col[0] for col in cursor.description]
            customers = [dict(zip(supp_cols, row)) for row in cursor.fetchall()]

            # Query Ecer Names List
            ecers = ['Khusus Ecer']
            try:
                cursor.execute("SELECT DISTINCT ecer FROM tb_supp WHERE ecer IS NOT NULL AND ecer <> '' AND nm_supp <> 'Terhapus' ORDER BY ecer ASC")
                db_ecers = [r[0] for r in cursor.fetchall() if r[0]]
                for e in db_ecers:
                    if e not in ecers:
                        ecers.append(e)
            except Exception:
                pass

            # Query Product List with Stock Qty
            cursor.execute("SELECT id_product, nm_product, price, qty FROM tb_product ORDER BY nm_product ASC")
            prod_cols = [col[0] for col in cursor.description]
            products = [dict(zip(prod_cols, row)) for row in cursor.fetchall()]

            # Query Banks List
            banks = []
            try:
                cursor.execute("SELECT id, nama_bank, no_rekening FROM m_bank ORDER BY nama_bank ASC")
                b_cols = [col[0] for col in cursor.description]
                banks = [dict(zip(b_cols, r)) for r in cursor.fetchall()]
            except Exception:
                pass

            # Query Sales Persons List
            sales_persons = ['sales A', 'sales B', 'sales C']
            try:
                cursor.execute("SELECT salesname FROM tb_sales ORDER BY salesname ASC")
                db_sales = [r[0] for r in cursor.fetchall() if r[0]]
                for s in db_sales:
                    if s not in sales_persons:
                        sales_persons.append(s)
            except Exception:
                pass

        return Response({
            'status': True,
            'data': so_list,
            'customers': customers,
            'products': products,
            'banks': banks,
            'ecers': ecers,
            'sales_persons': sales_persons,
        }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({
            'status': False,
            'message': f'Gagal mengambil data Barang Keluar: {str(e)}'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

@api_view(['GET'])
def get_barang_keluar_detail(request):
    """
    Mengambil detail 1 transaksi SO1 beserta items so2 dan riwayat bayar asp
    """
    try:
        id_so = request.GET.get('id_so1', request.GET.get('id_so', '')).strip()
        if not id_so:
            return Response({'status': False, 'message': 'ID SO wajib diisi.'}, status=status.HTTP_400_BAD_REQUEST)

        with connection.cursor() as cursor:
            # Query SO1 Header
            cursor.execute("""
                SELECT p.id_so1, p.tgl_so, p.id_customer, p.disc_nominal, p.disc_persen, p.ppn_persen,
                       p.net_total, p.dibuat_oleh, p.dibuat_tgl, p.status, p.ket, p.hutang, p.sudah_bayar,
                       p.ongkir, p.tempo, p.tgl_tempo, p.via,
                       s.nm_supp as nm_customer, s.nm_supp, s.hp, s.email, s.alamat, COALESCE(u.nm_user, p.dibuat_oleh) as nm_user,
                       CONCAT_WS(' - ', NULLIF(TRIM(mb.nama_bank), ''), NULLIF(TRIM(mb.no_rekening), '')) as bank_info,
                       mb.nama_bank, mb.no_rekening
                FROM so1 p
                LEFT JOIN tb_supp s ON p.id_customer = s.id_supp
                LEFT JOIN tb_user u ON p.dibuat_oleh = u.id_user
                LEFT JOIN m_bank mb ON mb.id = p.via
                WHERE p.id_so1 = %s
            """, [id_so])
            row = cursor.fetchone()
            if not row:
                return Response({'status': False, 'message': 'Transaksi tidak ditemukan.'}, status=status.HTTP_404_NOT_FOUND)

            columns = [col[0] for col in cursor.description]
            so_header = dict(zip(columns, row))
            so_header['net_total'] = float(so_header['net_total']) if so_header['net_total'] else 0.0
            so_header['sudah_bayar'] = float(so_header['sudah_bayar']) if so_header['sudah_bayar'] else 0.0
            so_header['hutang'] = float(so_header['hutang']) if so_header['hutang'] else 0.0
            so_header['disc_nominal'] = float(so_header['disc_nominal']) if so_header['disc_nominal'] else 0.0
            so_header['disc_persen'] = float(so_header['disc_persen']) if so_header['disc_persen'] else 0.0
            so_header['ppn_persen'] = float(so_header['ppn_persen']) if so_header['ppn_persen'] else 0.0
            so_header['ongkir'] = float(so_header['ongkir']) if so_header['ongkir'] else 0.0
            so_header['tgl_so'] = str(so_header['tgl_so']) if so_header['tgl_so'] else ''

            # Query Detail Items so2
            cursor.execute("""
                SELECT r.id_so2, r.id_so1, r.id_bahan, r.qty, r.harga, r.total, r.disc_nominal, r.disc_persen,
                       COALESCE(NULLIF(TRIM(p.nm_product), ''), NULLIF(TRIM(r.id_bahan), ''), '-') as nm_product,
                       COALESCE(NULLIF(TRIM(p.nm_product), ''), NULLIF(TRIM(r.id_bahan), ''), '-') as nm_bahan,
                       'pcs' as satuan
                FROM so2 r
                LEFT JOIN tb_product p ON TRIM(r.id_bahan) = TRIM(p.id_product)
                WHERE r.id_so1 = %s
            """, [id_so])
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

            # Query Payment History ar
            cursor.execute("""
                SELECT id_ar as id_as, id_ar, id_so1, id_supp, tgl_bayar, sudah_bayar, ket, dibuat_oleh, dibuat_tgl
                FROM ar
                WHERE id_so1 = %s AND sudah_bayar > 0
                ORDER BY tgl_bayar ASC, id_ar ASC
            """, [id_so])
            pay_cols = [col[0] for col in cursor.description]
            payments = []
            for pay_row in cursor.fetchall():
                p_item = dict(zip(pay_cols, pay_row))
                p_item['sudah_bayar'] = float(p_item['sudah_bayar']) if p_item['sudah_bayar'] else 0.0
                p_item['tgl_bayar'] = str(p_item['tgl_bayar']) if p_item['tgl_bayar'] else ''
                payments.append(p_item)

            # Fallback jika payments kosong tapi sudah_bayar > 0
            if not payments and so_header['sudah_bayar'] > 0:
                payments.append({
                    'id_as': 0,
                    'id_ar': 0,
                    'id_so1': id_so,
                    'id_supp': so_header.get('id_customer', ''),
                    'tgl_bayar': so_header.get('tgl_so', ''),
                    'sudah_bayar': so_header['sudah_bayar'],
                    'ket': 'Pembayaran Lunas / Tunai',
                    'dibuat_oleh': so_header.get('dibuat_oleh', 'admin')
                })

        return Response({
            'status': True,
            'so1': so_header,
            'header': so_header,
            'so2': items,
            'items': items,
            'payments': payments
        }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({
            'status': False,
            'message': f'Gagal mengambil detail transaksi: {str(e)}'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

@api_view(['POST'])
def save_barang_keluar(request):
    """
    Tambah Baru (Insert) atau Edit (Update) Transaksi Sales Order / Barang Keluar
    Sesuai input_so.php dengan Cek Validasi Stok Barang
    """
    try:
        data = request.data
        id_so1 = data.get('id_so1', 'new').strip()
        tgl_so = data.get('tgl_so') or datetime.date.today().strftime('%Y-%m-%d')
        id_customer = data.get('id_customer', '').strip()
        disc_nominal = float(data.get('disc_nominal', 0) or 0)
        disc_persen = float(data.get('disc_persen', 0) or 0)
        ppn_persen = float(data.get('ppn_persen', 10) or 0)
        ongkir = float(data.get('ongkir', 0) or 0)
        ket = data.get('ket', '').strip()
        user = data.get('user', 'admin').strip()
        bank_via = str(data.get('bank') or data.get('via') or '').strip()
        ecername = str(data.get('ecername') or '').strip()
        salesperson = str(data.get('salesperson') or '').strip()
        tempo_input = str(data.get('tempo') or 'Cash').strip()
        items = data.get('items', [])

        tgl_tempo = tgl_so
        if tempo_input and tempo_input.lower() != 'cash':
            try:
                days = int(tempo_input)
                tgl_dt = datetime.datetime.strptime(tgl_so, '%Y-%m-%d')
                tgl_tempo = (tgl_dt + datetime.timedelta(days=days)).strftime('%Y-%m-%d')
            except Exception:
                tgl_tempo = tgl_so

        if not id_customer:
            return Response({'status': False, 'message': 'Customer wajib dipilih.'}, status=status.HTTP_400_BAD_REQUEST)
        if not items:
            return Response({'status': False, 'message': 'Pilih minimal 1 barang.'}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            with connection.cursor() as cursor:
                # 1. VALDASI STOK BARANG
                # Jika edit, kembalikan stok lama sementara untuk pengecekan akurat
                if id_so1 != 'new' and id_so1:
                    cursor.execute("SELECT id_bahan, qty FROM so2 WHERE id_so1 = %s", [id_so1])
                    old_items = cursor.fetchall()
                    for o_bahan, o_qty in old_items:
                        cursor.execute("UPDATE tb_product SET qty = qty + %s WHERE id_product = %s", [o_qty, o_bahan])

                # Process new items & check stock
                subtotal = 0.0
                processed_items = []
                for it in items:
                    id_bahan = it.get('id_bahan', '').strip()
                    qty = float(it.get('qty', 0) or 0)
                    harga = float(it.get('harga', 0) or 0)
                    d_nom = float(it.get('disc_nominal', 0) or 0)
                    d_prc = float(it.get('disc_persen', 0) or 0)

                    # Query stok barang saat ini
                    cursor.execute("SELECT nm_product, qty FROM tb_product WHERE id_product = %s", [id_bahan])
                    p_row = cursor.fetchone()
                    if not p_row:
                        raise Exception(f"Barang ID {id_bahan} tidak ditemukan.")

                    p_name, current_stock = p_row[0], float(p_row[1] or 0)
                    if qty > current_stock or current_stock <= 0:
                        raise Exception(f"Stok barang '{p_name}' tidak mencukupi (Stok saat ini: {int(current_stock)}). Transaksi dibatalkan.")

                    item_total = (harga * qty) - (d_nom * qty) - (qty * harga * (d_prc / 100.0))
                    if item_total < 0:
                        item_total = 0.0

                    subtotal += item_total
                    processed_items.append({
                        'id_bahan': id_bahan,
                        'qty': qty,
                        'harga': harga,
                        'disc_nominal': d_nom,
                        'disc_persen': d_prc,
                        'total': item_total
                    })

                dpp = subtotal - disc_nominal - (subtotal * (disc_persen / 100.0))
                if dpp < 0:
                    dpp = 0.0
                ppn_val = dpp * (ppn_persen / 100.0)
                net_total = dpp + ppn_val + ongkir

                if id_so1 == 'new' or not id_so1:
                    # TAMBAH BARU (INSERT)
                    new_so_id = generate_so_key()
                    
                    try:
                        cursor.execute("""
                            INSERT INTO so1 (id_so1, tgl_so, id_customer, disc_nominal, disc_persen, ppn_persen, net_total,
                                             dibuat_oleh, dibuat_tgl, ket, hutang, sudah_bayar, status, ongkir, via, tempo, tgl_tempo, salesperson, id_bank)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        """, [new_so_id, tgl_so, id_customer, disc_nominal, disc_persen, ppn_persen, net_total,
                              user, datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'), ket, net_total, 0, '1', ongkir,
                              bank_via, tempo_input, tgl_tempo, salesperson, bank_via])
                    except Exception:
                        cursor.execute("""
                            INSERT INTO so1 (id_so1, tgl_so, id_customer, disc_nominal, disc_persen, ppn_persen, net_total,
                                             dibuat_oleh, dibuat_tgl, ket, hutang, sudah_bayar, status, ongkir, via, tempo, tgl_tempo)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        """, [new_so_id, tgl_so, id_customer, disc_nominal, disc_persen, ppn_persen, net_total,
                              user, datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'), ket, net_total, 0, '1', ongkir,
                              bank_via, tempo_input, tgl_tempo])

                    # Record awal di asp (atau ar)
                    cursor.execute("""
                        INSERT INTO asp (id_po1, id_supp, tgl_bayar, sudah_bayar, ket, dibuat_oleh, dibuat_tgl)
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """, [new_so_id, id_customer, datetime.date.today().strftime('%Y-%m-%d'), 0, '', user, datetime.date.today().strftime('%Y-%m-%d')])

                    # Insert detail so2 & kelola pengurangan stok
                    for p_item in processed_items:
                        so2_id = generate_so2_key()
                        cursor.execute("""
                            INSERT INTO so2 (id_so2, id_so1, id_bahan, qty, harga, total, disc_nominal, disc_persen)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        """, [so2_id, new_so_id, p_item['id_bahan'], p_item['qty'], p_item['harga'], p_item['total'], p_item['disc_nominal'], p_item['disc_persen']])

                        # Potong stok barang
                        cursor.execute("""
                            UPDATE tb_product SET qty = qty - %s WHERE id_product = %s
                        """, [p_item['qty'], p_item['id_bahan']])

                    target_so_id = new_so_id
                else:
                    # EDIT (UPDATE)
                    # Hapus so2 lama
                    cursor.execute("DELETE FROM so2 WHERE id_so1 = %s", [id_so1])

                    # Recalculate hutang (net_total - sudah_bayar)
                    cursor.execute("SELECT sudah_bayar FROM so1 WHERE id_so1 = %s", [id_so1])
                    s_row = cursor.fetchone()
                    sudah_bayar_existing = float(s_row[0] or 0) if s_row else 0.0
                    new_hutang = net_total - sudah_bayar_existing
                    if new_hutang < 0:
                        new_hutang = 0.0

                    try:
                        cursor.execute("""
                            UPDATE so1 SET tgl_so = %s, id_customer = %s, disc_nominal = %s, disc_persen = %s,
                                           ppn_persen = %s, net_total = %s, hutang = %s, ongkir = %s,
                                           dibuat_oleh = %s, diubah_tgl = %s, ket = %s, via = %s, tempo = %s, tgl_tempo = %s,
                                           salesperson = %s, id_bank = %s
                            WHERE id_so1 = %s
                        """, [tgl_so, id_customer, disc_nominal, disc_persen, ppn_persen, net_total,
                              new_hutang, ongkir, user, datetime.date.today().strftime('%Y-%m-%d'), ket,
                              bank_via, tempo_input, tgl_tempo, salesperson, bank_via, id_so1])
                    except Exception:
                        cursor.execute("""
                            UPDATE so1 SET tgl_so = %s, id_customer = %s, disc_nominal = %s, disc_persen = %s,
                                           ppn_persen = %s, net_total = %s, hutang = %s, ongkir = %s,
                                           dibuat_oleh = %s, diubah_tgl = %s, ket = %s, via = %s, tempo = %s, tgl_tempo = %s
                            WHERE id_so1 = %s
                        """, [tgl_so, id_customer, disc_nominal, disc_persen, ppn_persen, net_total,
                              new_hutang, ongkir, user, datetime.date.today().strftime('%Y-%m-%d'), ket,
                              bank_via, tempo_input, tgl_tempo, id_so1])

                    # Re-insert so2 & potong stok
                    for p_item in processed_items:
                        so2_id = generate_so2_key()
                        cursor.execute("""
                            INSERT INTO so2 (id_so2, id_so1, id_bahan, qty, harga, total, disc_nominal, disc_persen)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        """, [so2_id, id_so1, p_item['id_bahan'], p_item['qty'], p_item['harga'], p_item['total'], p_item['disc_nominal'], p_item['disc_persen']])

                        # Potong stok barang
                        cursor.execute("""
                            UPDATE tb_product SET qty = qty - %s WHERE id_product = %s
                        """, [p_item['qty'], p_item['id_bahan']])

                    target_so_id = id_so1

        return Response({
            'status': True,
            'message': 'Transaksi Barang Keluar berhasil disimpan.',
            'id_so1': target_so_id
        }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({
            'status': False,
            'message': str(e)
        }, status=status.HTTP_400_BAD_REQUEST)

@api_view(['POST'])
def delete_barang_keluar(request):
    """
    Hapus Transaksi SO1 & SO2, serta kembalikan Stok Barang ke tb_product
    """
    try:
        id_so1 = request.data.get('id_so1', '').strip()
        if not id_so1:
            return Response({'status': False, 'message': 'ID SO wajib diisi.'}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            with connection.cursor() as cursor:
                # 1. Kembalikan stok barang dari so2
                cursor.execute("SELECT id_bahan, qty FROM so2 WHERE id_so1 = %s", [id_so1])
                so2_items = cursor.fetchall()
                for id_bahan, qty in so2_items:
                    cursor.execute("UPDATE tb_product SET qty = qty + %s WHERE id_product = %s", [qty, id_bahan])

                # 2. Hapus detail so2, riwayat bayar asp, dan header so1
                cursor.execute("DELETE FROM so2 WHERE id_so1 = %s", [id_so1])
                cursor.execute("DELETE FROM ar WHERE id_so1 = %s", [id_so1])
                cursor.execute("DELETE FROM so1 WHERE id_so1 = %s", [id_so1])

        return Response({
            'status': True,
            'message': 'Transaksi Barang Keluar berhasil dihapus dan stok dikembalikan.'
        }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({
            'status': False,
            'message': f'Gagal menghapus transaksi: {str(e)}'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

@api_view(['POST'])
def bayar_barang_keluar(request):
    """
    Input Pembayaran Piutang Berkelompok / Tunggal Customer untuk Barang Keluar
    """
    try:
        user = request.data.get('dibuat_oleh', request.data.get('user', 'admin')).strip()
        items = request.data.get('items', request.data.get('payments', []))
        tgl_bayar = request.data.get('tgl_bayar') or datetime.date.today().strftime('%Y-%m-%d')
        ket_global = request.data.get('ket', '').strip()

        if not items and request.data.get('id_so1'):
            items = [{
                'id_so1': request.data.get('id_so1'),
                'id_customer': request.data.get('id_customer', ''),
                'bayar': request.data.get('bayar', request.data.get('nominal_bayar', 0))
            }]

        if not items:
            return Response({'status': False, 'message': 'Daftar pembayaran kosong.'}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            with connection.cursor() as cursor:
                for item in items:
                    id_so1 = str(item.get('id_so1', '')).strip()
                    id_customer = str(item.get('id_customer', '')).strip()
                    nominal = float(item.get('bayar', item.get('nominal_bayar', 0)) or 0)
                    ket = item.get('ket', ket_global).strip()

                    if not id_so1 or nominal <= 0:
                        continue

                    # Insert ke table ar
                    cursor.execute("""
                        INSERT INTO ar (id_so1, id_supp, tgl_bayar, sudah_bayar, ket, dibuat_oleh, dibuat_tgl)
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """, [id_so1, id_customer, tgl_bayar, nominal, ket, user, datetime.date.today().strftime('%Y-%m-%d')])

                    # Update so1 sudah_bayar & hutang
                    cursor.execute("""
                        UPDATE so1 
                        SET sudah_bayar = sudah_bayar + %s,
                            hutang = CASE WHEN (hutang - %s) < 0 THEN 0 ELSE (hutang - %s) END
                        WHERE id_so1 = %s
                    """, [nominal, nominal, nominal, id_so1])

        return Response({
            'status': True,
            'message': 'Pembayaran berhasil diproses.'
        }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({
            'status': False,
            'message': f'Gagal memproses pembayaran: {str(e)}'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

@api_view(['POST'])
def delete_bayar_barang_keluar(request):
    """
    Hapus 1 catatan pembayaran di ar dan kurangi nilai sudah_bayar di so1
    """
    try:
        id_ar = request.data.get('id_ar', request.data.get('id_as'))
        id_so1 = request.data.get('id_so1', '').strip()
        sudah_bayar = float(request.data.get('sudah_bayar', 0) or 0)

        if not id_ar and not id_so1:
            return Response({'status': False, 'message': 'Data tidak lengkap.'}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            with connection.cursor() as cursor:
                if id_ar:
                    cursor.execute("SELECT id_so1, sudah_bayar FROM ar WHERE id_ar = %s", [id_ar])
                    pay_row = cursor.fetchone()
                    if pay_row:
                        id_so1 = pay_row[0]
                        sudah_bayar = float(pay_row[1] or 0)
                    cursor.execute("DELETE FROM ar WHERE id_ar = %s", [id_ar])
                elif id_so1:
                    cursor.execute("DELETE FROM ar WHERE id_so1 = %s", [id_so1])

                if id_so1 and sudah_bayar > 0:
                    cursor.execute("""
                        UPDATE so1 
                        SET sudah_bayar = CASE WHEN (sudah_bayar - %s) < 0 THEN 0 ELSE (sudah_bayar - %s) END,
                            hutang = CASE WHEN (net_total - (sudah_bayar - %s)) < 0 THEN 0 ELSE (net_total - (sudah_bayar - %s)) END
                        WHERE id_so1 = %s
                    """, [sudah_bayar, sudah_bayar, sudah_bayar, sudah_bayar, id_so1])

        return Response({
            'status': True,
            'message': 'Pembayaran berhasil dihapus.'
        }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({
            'status': False,
            'message': f'Gagal menghapus pembayaran: {str(e)}'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
