from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status
from django.db import connection

@api_view(['GET'])
def get_laporan_jatuh_tempo(request):
    """
    Mengambil Laporan Jatuh Tempo (so1 + so2 join tb_supp, m_bank & tb_product)
    Referensi: jatuh_tempo_report.php
    Query: hutang <> '0' dan status <> '4'
    Mendukung filter: tgl1, tgl2, supplier, search
    """
    try:
        tgl1 = request.GET.get('tgl1', '').strip()
        tgl2 = request.GET.get('tgl2', '').strip()
        supplier = request.GET.get('supplier', '').strip()
        search_val = request.GET.get('search', '').strip()

        where_clauses = ["b.hutang <> '0'", "b.status <> '4'"]
        params = []

        if tgl1:
            where_clauses.append("b.tgl_tempo >= %s")
            params.append(tgl1)
        if tgl2:
            where_clauses.append("b.tgl_tempo <= %s")
            params.append(tgl2)

        if supplier and supplier.lower() != 'all':
            where_clauses.append("(d.nm_supp = %s OR b.id_customer = %s)")
            params.extend([supplier, supplier])

        if search_val:
            where_clauses.append("(b.id_so1 LIKE %s OR d.nm_supp LIKE %s OR p.nm_product LIKE %s OR k.nama_bank LIKE %s OR k.no_rekening LIKE %s)")
            params.extend([f"%{search_val}%", f"%{search_val}%", f"%{search_val}%", f"%{search_val}%", f"%{search_val}%"])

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

            # 2. Query Data Transaksi SO (so1 join tb_supp & m_bank)
            so_query = f"""
                SELECT DISTINCT b.id_so1, b.tgl_so, b.tgl_tempo, b.id_customer, b.salesperson, 
                                b.net_total, b.ppn_persen, b.sudah_bayar, b.hutang, b.disc_nominal, b.ongkir, 
                                d.nm_supp, k.nama_bank, k.no_rekening
                FROM so1 b 
                LEFT JOIN tb_supp d ON d.id_supp = b.id_customer
                LEFT JOIN m_bank k ON k.id = b.id_bank
                LEFT JOIN so2 s2 ON s2.id_so1 = b.id_so1
                LEFT JOIN tb_product p ON s2.id_bahan = p.id_product
                {where_sql}
                ORDER BY b.tgl_tempo ASC, b.id_so1 ASC
            """
            cursor.execute(so_query, params)
            so_rows = cursor.fetchall()

            if not so_rows:
                return Response({
                    'status': True,
                    'suppliers': suppliers,
                    'grand_total': 0.0,
                    'total_count': 0,
                    'data': []
                }, status=status.HTTP_200_OK)

            so_ids = [row[0] for row in so_rows]

            # 3. Query Detail Barang Paling Efisien untuk seluruh SO yang ada
            format_strings = ','.join(['%s'] * len(so_ids))
            detail_query = f"""
                SELECT s2.id_so1, s2.id_bahan, s2.qty, s2.harga, s2.disc_persen, s2.disc_nominal, s2.total, p.nm_product 
                FROM so2 s2 
                JOIN tb_product p ON s2.id_bahan = p.id_product 
                WHERE s2.id_so1 IN ({format_strings})
                ORDER BY s2.id_so2 ASC
            """
            cursor.execute(detail_query, so_ids)
            detail_rows = cursor.fetchall()

            # Group items by id_so1
            items_map = {}
            for row in detail_rows:
                id_so = row[0]
                item_data = {
                    'id_bahan': row[1] or '',
                    'qty': float(row[2] or 0),
                    'harga': float(row[3] or 0),
                    'disc_persen': float(row[4] or 0),
                    'disc_nominal': float(row[5] or 0),
                    'total': float(row[6] or 0),
                    'nm_product': row[7] or ''
                }
                if id_so not in items_map:
                    items_map[id_so] = []
                items_map[id_so].append(item_data)

            # Assemble result list
            result_list = []
            grand_total = 0.0

            for row in so_rows:
                id_so1 = row[0]
                tgl_so = str(row[1]) if row[1] else ''
                tgl_tempo = str(row[2]) if row[2] else ''
                id_customer = row[3] or ''
                salesperson = row[4] or ''
                net_total = float(row[5] or 0)
                ppn_persen = float(row[6] or 0)
                sudah_bayar = float(row[7] or 0)
                disc_nominal = float(row[9] or 0)
                ongkir = float(row[10] or 0)
                nm_supp = row[11] or 'Customer'
                nama_bank = row[12] or ''
                no_rekening = row[13] or ''

                if nama_bank and no_rekening:
                    bank_display = f"{nama_bank} - {no_rekening}"
                elif nama_bank:
                    bank_display = nama_bank
                else:
                    bank_display = "-"

                ppn_nilai = net_total * (ppn_persen / 100.0)
                total_dengan_ppn = net_total + ppn_nilai
                sisa = total_dengan_ppn - sudah_bayar
                grand_total += total_dengan_ppn

                result_list.append({
                    'id_po1': id_so1,
                    'id_so1': id_so1,
                    'tgl_po': tgl_so,
                    'tgl_so': tgl_so,
                    'tgl_tempo': tgl_tempo,
                    'id_supplier': id_customer,
                    'salesperson': salesperson,
                    'nm_supp': nm_supp,
                    'nama_bank': nama_bank,
                    'no_rekening': no_rekening,
                    'bank_display': bank_display,
                    'net_total': total_dengan_ppn,
                    'net_total_raw': net_total,
                    'ppn_persen': ppn_persen,
                    'ppn_nilai': ppn_nilai,
                    'sudah_bayar': sudah_bayar,
                    'sisa': sisa if sisa > 0 else 0.0,
                    'biaya_potong': disc_nominal,
                    'ongkir': ongkir,
                    'items': items_map.get(id_so1, [])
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
            'message': f'Gagal mengambil laporan jatuh tempo: {str(e)}'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
