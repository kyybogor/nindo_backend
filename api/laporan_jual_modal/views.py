from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status
from django.db import connection

@api_view(['GET'])
def get_laporan_jual_modal(request):
    """
    Mengambil Laporan Jual vs Modal (so1 + so2 join tb_supp, tb_product, tb_product_modal)
    Referensi: jualvsmodal_report.php
    Card per Transaksi memuat: nama customer, tanggal, tanggal tempo, no transaksi.
    Detail transaksi (saat diklik): rincian barang, harga jual, harga modal, total jual, total modal, dan untung.
    Mendukung filter: tgl1, tgl2, bln, th, supplier, search
    """
    try:
        tgl1 = request.GET.get('tgl1', '').strip()
        tgl2 = request.GET.get('tgl2', '').strip()
        bln = request.GET.get('bln', '').strip()
        th = request.GET.get('th', '').strip()
        supplier = request.GET.get('supplier', '').strip()
        search_val = request.GET.get('search', '').strip()

        where_clauses = ["b.status <> '4'"]
        params = []

        if tgl1:
            where_clauses.append("b.tgl_so >= %s")
            params.append(tgl1)
        if tgl2:
            where_clauses.append("b.tgl_so <= %s")
            params.append(tgl2)

        if bln:
            where_clauses.append("b.tgl_so LIKE %s")
            params.append(f"%-{bln.zfill(2)}-%")
        if th:
            where_clauses.append("b.tgl_so LIKE %s")
            params.append(f"{th}-%")

        if supplier and supplier.lower() != 'all':
            where_clauses.append("(d.nm_supp = %s OR b.id_customer = %s)")
            params.extend([supplier, supplier])

        if search_val:
            where_clauses.append("(b.id_so1 LIKE %s OR d.nm_supp LIKE %s OR p.nm_product LIKE %s)")
            params.extend([f"%{search_val}%", f"%{search_val}%", f"%{search_val}%"])

        where_sql = " WHERE " + " AND ".join(where_clauses)

        with connection.cursor() as cursor:
            # 1. Query List Customer / Supplier untuk dropdown filter
            cursor.execute("""
                SELECT id_supp, nm_supp 
                FROM tb_supp 
                WHERE (jenis = 'Customer' OR jenis IS NULL) AND nm_supp <> 'Terhapus' 
                ORDER BY nm_supp ASC
            """)
            suppliers = [{'id_supp': row[0], 'nm_supp': row[1]} for row in cursor.fetchall()]

            # 2. Query Data Transaksi SO (so1 join tb_supp)
            so_query = f"""
                SELECT DISTINCT b.id_so1, b.tgl_so, b.tgl_tempo, b.id_customer, b.salesperson, 
                                b.net_total, b.ppn_persen, d.nm_supp
                FROM so1 b 
                LEFT JOIN tb_supp d ON d.id_supp = b.id_customer
                LEFT JOIN so2 s2 ON s2.id_so1 = b.id_so1
                LEFT JOIN tb_product p ON s2.id_bahan = p.id_product
                {where_sql}
                ORDER BY b.tgl_so ASC, b.id_so1 ASC
            """
            cursor.execute(so_query, params)
            so_rows = cursor.fetchall()

            if not so_rows:
                return Response({
                    'status': True,
                    'suppliers': suppliers,
                    'grand_total_jual': 0.0,
                    'grand_total_modal': 0.0,
                    'grand_untung': 0.0,
                    'total_count': 0,
                    'data': []
                }, status=status.HTTP_200_OK)

            so_ids = [row[0] for row in so_rows]

            # 3. Query Detail Barang & Modal Paling Efisien untuk seluruh SO yang ada
            format_strings = ','.join(['%s'] * len(so_ids))
            detail_query = f"""
                SELECT s2.id_so1, s2.id_bahan, s2.qty, s2.harga, s2.total, p.nm_product, 
                       DATE_FORMAT(s1.tgl_so, '%%m') as bln_so,
                       DATE_FORMAT(s1.tgl_so, '%%Y') as th_so
                FROM so2 s2 
                JOIN tb_product p ON s2.id_bahan = p.id_product 
                JOIN so1 s1 ON s1.id_so1 = s2.id_so1
                WHERE s2.id_so1 IN ({format_strings})
                ORDER BY s2.id_so2 ASC
            """
            cursor.execute(detail_query, so_ids)
            detail_rows = cursor.fetchall()

            # Query Modal dictionary for products
            cursor.execute("SELECT id_product, hrg, bln, th FROM tb_product_modal")
            modal_rows = cursor.fetchall()
            modal_map = {}
            for m in modal_rows:
                key = f"{m[0]}_{m[2]}_{m[3]}"  # idproduct_bln_th
                modal_map[key] = float(m[1] or 0)

            # Group items by id_so1
            items_map = {}
            so_modal_totals = {}

            for row in detail_rows:
                id_so = row[0]
                id_bahan = row[1] or ''
                qty = float(row[2] or 0)
                harga_jual = float(row[3] or 0)
                total_jual_item = float(row[4] or 0)
                nm_product = row[5] or ''
                bln_so = str(row[6] or '')
                th_so = str(row[7] or '')

                # Lookup modal price from tb_product_modal
                modal_key = f"{id_bahan}_{bln_so}_{th_so}"
                harga_modal = modal_map.get(modal_key, 0.0)
                total_modal_item = harga_modal * qty
                untung_item = total_jual_item - total_modal_item

                item_data = {
                    'id_bahan': id_bahan,
                    'nm_product': nm_product,
                    'qty': qty,
                    'harga_jual': harga_jual,
                    'harga_modal': harga_modal,
                    'total_jual': total_jual_item,
                    'total_modal': total_modal_item,
                    'untung': untung_item
                }

                if id_so not in items_map:
                    items_map[id_so] = []
                    so_modal_totals[id_so] = 0.0

                items_map[id_so].append(item_data)
                so_modal_totals[id_so] += total_modal_item

            # Assemble result list
            result_list = []
            grand_total_jual = 0.0
            grand_total_modal = 0.0

            for row in so_rows:
                id_so1 = row[0]
                tgl_so = str(row[1]) if row[1] else ''
                tgl_tempo = str(row[2]) if row[2] else ''
                id_customer = row[3] or ''
                salesperson = row[4] or ''
                net_total_raw = float(row[5] or 0)
                ppn_persen = float(row[6] or 0)
                nm_supp = row[7] or 'Customer'

                ppn_nilai = net_total_raw * (ppn_persen / 100.0)
                total_jual = net_total_raw + ppn_nilai
                total_modal = so_modal_totals.get(id_so1, 0.0)
                untung = total_jual - total_modal

                grand_total_jual += total_jual
                grand_total_modal += total_modal

                result_list.append({
                    'id_po1': id_so1,
                    'id_so1': id_so1,
                    'tgl_po': tgl_so,
                    'tgl_so': tgl_so,
                    'tgl_tempo': tgl_tempo,
                    'id_supplier': id_customer,
                    'salesperson': salesperson,
                    'nm_supp': nm_supp,
                    'total_jual': total_jual,
                    'total_modal': total_modal,
                    'untung': untung,
                    'items': items_map.get(id_so1, [])
                })

        grand_untung = grand_total_jual - grand_total_modal

        return Response({
            'status': True,
            'suppliers': suppliers,
            'grand_total_jual': grand_total_jual,
            'grand_total_modal': grand_total_modal,
            'grand_untung': grand_untung,
            'grand_total': grand_total_jual,
            'total_count': len(result_list),
            'data': result_list
        }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({
            'status': False,
            'message': f'Gagal mengambil laporan jual vs modal: {str(e)}'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
