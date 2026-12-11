import datetime
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status
from django.db import connection

@api_view(['GET'])
def get_laporan_barang_masuk(request):
    """
    Mengambil Laporan Barang Masuk (po1 + po2 join tb_supp & tb_product)
    Referensi: barang_masuk_report.php
    Mendukung filter: tgl1, tgl2, supplier, search
    """
    try:
        tgl1 = request.GET.get('tgl1', '').strip()
        tgl2 = request.GET.get('tgl2', '').strip()
        supplier = request.GET.get('supplier', '').strip()
        search_val = request.GET.get('search', '').strip()

        where_clauses = []
        params = []

        if tgl1:
            where_clauses.append("b.tgl_po >= %s")
            params.append(tgl1)
        if tgl2:
            where_clauses.append("b.tgl_po <= %s")
            params.append(tgl2)

        if supplier and supplier.lower() != 'all':
            where_clauses.append("(d.nm_supp = %s OR b.id_supplier = %s)")
            params.extend([supplier, supplier])

        if search_val:
            where_clauses.append("(b.id_po1 LIKE %s OR d.nm_supp LIKE %s OR p.nm_product LIKE %s)")
            params.extend([f"%{search_val}%", f"%{search_val}%", f"%{search_val}%"])

        where_sql = (" WHERE " + " AND ".join(where_clauses)) if where_clauses else ""

        with connection.cursor() as cursor:
            # 1. Query List Supplier untuk dropdown filter
            cursor.execute("""
                SELECT id_supp, nm_supp 
                FROM tb_supp 
                WHERE (jenis = 'Supplier' OR jenis IS NULL) AND nm_supp <> 'Terhapus' 
                ORDER BY nm_supp ASC
            """)
            suppliers = [{'id_supp': row[0], 'nm_supp': row[1]} for row in cursor.fetchall()]

            # 2. Query Data Transaksi PO (po1 join tb_supp)
            # Query utama po1
            po_query = f"""
                SELECT DISTINCT b.id_po1, b.tgl_po, b.id_supplier, b.net_total, b.sudah_bayar, b.hutang, b.disc_nominal, d.nm_supp
                FROM po1 b 
                LEFT JOIN tb_supp d ON d.id_supp = b.id_supplier
                LEFT JOIN po2 s2 ON s2.id_po1 = b.id_po1
                LEFT JOIN tb_product p ON s2.id_bahan = p.id_product
                {where_sql}
                ORDER BY b.tgl_po ASC, b.id_po1 ASC
            """
            cursor.execute(po_query, params)
            po_rows = cursor.fetchall()

            if not po_rows:
                return Response({
                    'status': True,
                    'suppliers': suppliers,
                    'grand_total': 0.0,
                    'total_count': 0,
                    'data': []
                }, status=status.HTTP_200_OK)

            po_ids = [row[0] for row in po_rows]

            # 3. Query Detail Barang Paling Efisien untuk seluruh PO yang ada
            format_strings = ','.join(['%s'] * len(po_ids))
            detail_query = f"""
                SELECT s2.id_po1, s2.id_bahan, s2.qty, s2.harga, s2.disc_persen, s2.disc_nominal, s2.total, p.nm_product 
                FROM po2 s2 
                JOIN tb_product p ON s2.id_bahan = p.id_product 
                WHERE s2.id_po1 IN ({format_strings})
                ORDER BY s2.id_po2 ASC
            """
            cursor.execute(detail_query, po_ids)
            detail_rows = cursor.fetchall()

            # Group items by id_po1
            items_map = {}
            for row in detail_rows:
                id_po = row[0]
                item_data = {
                    'id_bahan': row[1] or '',
                    'qty': float(row[2] or 0),
                    'harga': float(row[3] or 0),
                    'disc_persen': float(row[4] or 0),
                    'disc_nominal': float(row[5] or 0),
                    'total': float(row[6] or 0),
                    'nm_product': row[7] or ''
                }
                if id_po not in items_map:
                    items_map[id_po] = []
                items_map[id_po].append(item_data)

            # Assemble result list
            result_list = []
            grand_total = 0.0

            for row in po_rows:
                id_po1 = row[0]
                tgl_po = str(row[1]) if row[1] else ''
                id_supp = row[2] or ''
                net_total = float(row[3] or 0)
                sudah_bayar = float(row[4] or 0)
                hutang = float(row[5] or 0)
                disc_nominal = float(row[6] or 0)
                nm_supp = row[7] or 'Supplier'

                sisa = net_total - sudah_bayar
                grand_total += net_total

                result_list.append({
                    'id_po1': id_po1,
                    'tgl_po': tgl_po,
                    'id_supplier': id_supp,
                    'nm_supp': nm_supp,
                    'net_total': net_total,
                    'sudah_bayar': sudah_bayar,
                    'sisa': sisa if sisa > 0 else 0.0,
                    'biaya_potong': disc_nominal,
                    'items': items_map.get(id_po1, [])
                })

        return Response({
            'status': True,
            'suppliers': suppliers,
            'grand_total': grand_total,
            'total_count': len(result_list),
            'data': result_list
        }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({
            'status': False,
            'message': f'Gagal mengambil laporan barang masuk: {str(e)}'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
