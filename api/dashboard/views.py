from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status
from django.db import connection
import datetime


@api_view(['GET'])
def get_dashboard_summary(request):
    """
    Dashboard utama: Agregasi data untuk:
    - Ringkasan KPI: total barang masuk, barang keluar, piutang, hutang
    - Chart barang masuk vs keluar (per bulan dalam rentang tgl1-tgl2)
    - Top 10 produk terlaris
    - Top 10 customer terbanyak belanja
    - Total transaksi hari ini
    Mendukung filter: tgl1, tgl2
    """
    try:
        tgl1 = request.GET.get('tgl1', '').strip()
        tgl2 = request.GET.get('tgl2', '').strip()

        # Default: bulan ini jika tidak ada filter
        today = datetime.date.today()
        if not tgl1:
            tgl1 = today.replace(day=1).strftime('%Y-%m-%d')
        if not tgl2:
            tgl2 = today.strftime('%Y-%m-%d')

        with connection.cursor() as cursor:

            # ============================================================
            # 1. KPI BARANG MASUK (po1)
            # ============================================================
            cursor.execute("""
                SELECT
                    COUNT(DISTINCT b.id_po1) AS total_transaksi,
                    COALESCE(SUM(b.net_total), 0) AS total_nilai,
                    COALESCE(SUM(b.sudah_bayar), 0) AS total_bayar,
                    COALESCE(SUM(b.net_total - b.sudah_bayar), 0) AS total_hutang
                FROM po1 b
                WHERE b.tgl_po >= %s AND b.tgl_po <= %s
            """, [tgl1, tgl2])
            row_masuk = cursor.fetchone()
            kpi_masuk = {
                'total_transaksi': int(row_masuk[0] or 0),
                'total_nilai': float(row_masuk[1] or 0),
                'total_bayar': float(row_masuk[2] or 0),
                'total_hutang': float(row_masuk[3] or 0),
            }

            # ============================================================
            # 2. KPI BARANG KELUAR (so1)
            # ============================================================
            cursor.execute("""
                SELECT
                    COUNT(DISTINCT s.id_so1) AS total_transaksi,
                    COALESCE(SUM(s.net_total), 0) AS total_nilai,
                    COALESCE(SUM(s.sudah_bayar), 0) AS total_bayar,
                    COALESCE(SUM(s.net_total - s.sudah_bayar), 0) AS total_piutang
                FROM so1 s
                WHERE s.tgl_so >= %s AND s.tgl_so <= %s
            """, [tgl1, tgl2])
            row_keluar = cursor.fetchone()
            kpi_keluar = {
                'total_transaksi': int(row_keluar[0] or 0),
                'total_nilai': float(row_keluar[1] or 0),
                'total_bayar': float(row_keluar[2] or 0),
                'total_piutang': float(row_keluar[3] or 0),
            }

            # ============================================================
            # 3. KPI HARI INI
            # ============================================================
            today_str = today.strftime('%Y-%m-%d')
            cursor.execute("""
                SELECT
                    COUNT(DISTINCT id_so1) AS trx_keluar,
                    COALESCE(SUM(net_total), 0) AS nilai_keluar
                FROM so1
                WHERE tgl_so = %s
            """, [today_str])
            row_today = cursor.fetchone()

            cursor.execute("""
                SELECT
                    COUNT(DISTINCT id_po1) AS trx_masuk,
                    COALESCE(SUM(net_total), 0) AS nilai_masuk
                FROM po1
                WHERE tgl_po = %s
            """, [today_str])
            row_today_masuk = cursor.fetchone()

            kpi_today = {
                'trx_keluar_hari_ini': int(row_today[0] or 0),
                'nilai_keluar_hari_ini': float(row_today[1] or 0),
                'trx_masuk_hari_ini': int(row_today_masuk[0] or 0),
                'nilai_masuk_hari_ini': float(row_today_masuk[1] or 0),
            }

            # ============================================================
            # 4. CHART DATA: Barang Masuk vs Keluar per bulan
            #    12 bulan terakhir dari tgl2
            # ============================================================
            cursor.execute("""
                SELECT
                    DATE_FORMAT(tgl_po, '%%Y-%%m') AS bulan,
                    COUNT(DISTINCT id_po1) AS jumlah_trx,
                    COALESCE(SUM(net_total), 0) AS total_nilai
                FROM po1
                WHERE tgl_po >= DATE_SUB(%s, INTERVAL 11 MONTH)
                  AND tgl_po <= %s
                GROUP BY DATE_FORMAT(tgl_po, '%%Y-%%m')
                ORDER BY bulan ASC
            """, [tgl2, tgl2])
            masuk_per_bulan = {row[0]: {'trx': int(row[1] or 0), 'nilai': float(row[2] or 0)} for row in cursor.fetchall()}

            cursor.execute("""
                SELECT
                    DATE_FORMAT(tgl_so, '%%Y-%%m') AS bulan,
                    COUNT(DISTINCT id_so1) AS jumlah_trx,
                    COALESCE(SUM(net_total), 0) AS total_nilai
                FROM so1
                WHERE tgl_so >= DATE_SUB(%s, INTERVAL 11 MONTH)
                  AND tgl_so <= %s
                GROUP BY DATE_FORMAT(tgl_so, '%%Y-%%m')
                ORDER BY bulan ASC
            """, [tgl2, tgl2])
            keluar_per_bulan = {row[0]: {'trx': int(row[1] or 0), 'nilai': float(row[2] or 0)} for row in cursor.fetchall()}

            # Buat 12 label bulan terakhir
            chart_labels = []
            chart_masuk_nilai = []
            chart_keluar_nilai = []
            tgl2_dt = datetime.date.fromisoformat(tgl2)
            for i in range(11, -1, -1):
                year = tgl2_dt.year
                month = tgl2_dt.month - i
                while month <= 0:
                    month += 12
                    year -= 1
                key = f'{year}-{month:02d}'
                chart_labels.append(key)
                chart_masuk_nilai.append(masuk_per_bulan.get(key, {}).get('nilai', 0.0))
                chart_keluar_nilai.append(keluar_per_bulan.get(key, {}).get('nilai', 0.0))

            chart_data = {
                'labels': chart_labels,
                'masuk': chart_masuk_nilai,
                'keluar': chart_keluar_nilai,
            }

            # ============================================================
            # 5. TOP 10 PRODUK TERLARIS (so2 dalam filter periode)
            # ============================================================
            cursor.execute("""
                SELECT
                    p.id_product,
                    p.nm_product,
                    SUM(s2.qty) AS total_qty,
                    SUM(s2.total) AS total_nilai
                FROM so2 s2
                JOIN so1 s1 ON s1.id_so1 = s2.id_so1
                JOIN tb_product p ON p.id_product = s2.id_bahan
                WHERE s1.tgl_so >= %s AND s1.tgl_so <= %s
                GROUP BY p.id_product, p.nm_product
                ORDER BY total_qty DESC
                LIMIT 10
            """, [tgl1, tgl2])
            top_products_raw = cursor.fetchall()
            top_products = [
                {
                    'id_product': row[0] or '',
                    'nm_product': row[1] or '',
                    'total_qty': float(row[2] or 0),
                    'total_nilai': float(row[3] or 0),
                }
                for row in top_products_raw
            ]

            # ============================================================
            # 6. TOP 10 CUSTOMER TERBANYAK BELANJA (so1 + tb_supp)
            # ============================================================
            cursor.execute("""
                SELECT
                    c.id_supp,
                    c.nm_supp,
                    COUNT(DISTINCT s.id_so1) AS total_trx,
                    SUM(s.net_total) AS total_belanja
                FROM so1 s
                JOIN tb_supp c ON c.id_supp = s.id_customer
                WHERE s.tgl_so >= %s AND s.tgl_so <= %s
                GROUP BY c.id_supp, c.nm_supp
                ORDER BY total_belanja DESC
                LIMIT 10
            """, [tgl1, tgl2])
            top_customers_raw = cursor.fetchall()
            top_customers = [
                {
                    'id_supp': row[0] or '',
                    'nm_supp': row[1] or '',
                    'total_trx': int(row[2] or 0),
                    'total_belanja': float(row[3] or 0),
                }
                for row in top_customers_raw
            ]

            # ============================================================
            # 7. JATUH TEMPO MENDATANG (7 hari ke depan)
            # ============================================================
            next7 = (today + datetime.timedelta(days=7)).strftime('%Y-%m-%d')
            cursor.execute("""
                SELECT COUNT(DISTINCT id_so1), COALESCE(SUM(net_total - sudah_bayar), 0)
                FROM so1
                WHERE tgl_tempo >= %s AND tgl_tempo <= %s
                  AND (net_total - sudah_bayar) > 0
            """, [today_str, next7])
            row_tempo = cursor.fetchone()
            kpi_jatuh_tempo = {
                'count': int(row_tempo[0] or 0),
                'total_piutang': float(row_tempo[1] or 0),
            }

            # ============================================================
            # 8. SUMMARY STOCK (tb_product)
            # ============================================================
            cursor.execute("""
                SELECT COUNT(*) AS total_produk,
                       COALESCE(SUM(qty), 0) AS total_stok
                FROM tb_product
                WHERE nm_product IS NOT NULL AND nm_product <> 'Terhapus'
            """)
            row_stock = cursor.fetchone()
            kpi_stock = {
                'total_produk': int(row_stock[0] or 0),
                'total_stok': float(row_stock[1] or 0),
            }
            cursor.execute("""
                SELECT DISTINCT s.id_supp, s.nm_supp 
                FROM tb_supp s 
                JOIN so1 p ON s.id_supp = p.id_customer 
                WHERE s.nm_supp <> 'Terhapus' AND p.hutang > 0 AND p.status <> '4'
                ORDER BY s.nm_supp ASC
            """)
            supp_rows = cursor.fetchall()

            tagihan_customers = []
            if supp_rows:
                supp_ids = [row[0] for row in supp_rows]
                format_strings = ','.join(['%s'] * len(supp_ids))
                cursor.execute(f"""
                    SELECT s.id_customer, s.id_so1, s.tgl_so, s.tgl_tempo, s.net_total, s.sudah_bayar, s.hutang,
                           s.disc_nominal, s.ongkir, s.ppn_persen, s.dibuat_oleh, d.nm_supp
                    FROM so1 s
                    LEFT JOIN tb_supp d ON d.id_supp = s.id_customer
                    WHERE s.id_customer IN ({format_strings}) AND s.hutang > 0 AND s.status <> '4'
                    ORDER BY s.tgl_so ASC, s.id_so1 ASC
                """, supp_ids)
                so_rows = cursor.fetchall()

                so_ids = [r[1] for r in so_rows]
                items_map = {}
                if so_ids:
                    so_fmt = ','.join(['%s'] * len(so_ids))
                    cursor.execute(f"""
                        SELECT s2.id_so1, s2.id_bahan, s2.qty, s2.harga, s2.disc_persen, s2.disc_nominal, s2.total, COALESCE(NULLIF(TRIM(p.nm_product), ''), s2.id_bahan) as nm_product 
                        FROM so2 s2 
                        LEFT JOIN tb_product p ON TRIM(s2.id_bahan) = TRIM(p.id_product) 
                        WHERE s2.id_so1 IN ({so_fmt})
                        ORDER BY s2.id_so2 ASC
                    """, so_ids)
                    for detail_row in cursor.fetchall():
                        id_so_key = detail_row[0]
                        if id_so_key not in items_map:
                            items_map[id_so_key] = []
                        prod_name = detail_row[7] or detail_row[1] or ''
                        items_map[id_so_key].append({
                            'id_bahan': detail_row[1] or '',
                            'qty': float(detail_row[2] or 0),
                            'harga': float(detail_row[3] or 0),
                            'disc_persen': float(detail_row[4] or 0),
                            'disc_nominal': float(detail_row[5] or 0),
                            'total': float(detail_row[6] or 0),
                            'nm_product': prod_name,
                            'nm_bahan': prod_name,
                        })

                orders_map = {}
                for r in so_rows:
                    cid = r[0]
                    id_so1 = r[1]
                    cust_name = r[11] or 'Customer'
                    net_total_raw = float(r[4] or 0)
                    ppn_persen = float(r[9] or 0)
                    ppn_nilai = net_total_raw * (ppn_persen / 100.0)
                    total_dengan_ppn = net_total_raw + ppn_nilai
                    sudah_bayar = float(r[5] or 0)
                    sisa_piutang = float(r[6] or 0)

                    item_obj = {
                        'id_po1': id_so1,
                        'id_so1': id_so1,
                        'tgl_so': str(r[2]) if r[2] else '',
                        'tgl_po': str(r[2]) if r[2] else '',
                        'tgl_tempo': str(r[3]) if r[3] else '',
                        'net_total': total_dengan_ppn,
                        'sudah_bayar': sudah_bayar,
                        'hutang': sisa_piutang,
                        'disc_nominal': float(r[7] or 0),
                        'ongkir': float(r[8] or 0),
                        'ppn_persen': ppn_persen,
                        'dibuat_oleh': r[10] or '',
                        'nm_customer': cust_name,
                        'nm_supp': cust_name,
                        'items': items_map.get(id_so1, [])
                    }
                    if cid not in orders_map:
                        orders_map[cid] = []
                    orders_map[cid].append(item_obj)

                for row in supp_rows:
                    cid = row[0]
                    cname = row[1]
                    cust_orders = orders_map.get(cid, [])
                    if cust_orders:
                        total_hutang_cust = sum(o['hutang'] for o in cust_orders)
                        tagihan_customers.append({
                            'id_customer': cid,
                            'nm_customer': cname,
                            'total_hutang': total_hutang_cust,
                            'total_transaksi': len(cust_orders),
                            'orders': cust_orders
                        })

        return Response({
            'status': True,
            'filter': {'tgl1': tgl1, 'tgl2': tgl2},
            'kpi_masuk': kpi_masuk,
            'kpi_keluar': kpi_keluar,
            'kpi_today': kpi_today,
            'kpi_jatuh_tempo': kpi_jatuh_tempo,
            'kpi_stock': kpi_stock,
            'chart_data': chart_data,
            'top_products': top_products,
            'top_customers': top_customers,
            'tagihan_customers': tagihan_customers,
        }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({
            'status': False,
            'message': f'Gagal mengambil data dashboard: {str(e)}'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
