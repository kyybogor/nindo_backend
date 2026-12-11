from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status
from django.db import connection

@api_view(['GET'])
def get_laporan_piutang_customer(request):
    """
    Mengambil Laporan Piutang Customer (tb_supp + so1 + ar)
    Referensi: utang_report2.php
    Card per Customer / Transaksi memuat: nama customer, total belanja, sudah bayar, dan sisa.
    Mendukung filter: tgl1, tgl2, supplier, search
    """
    try:
        tgl1 = request.GET.get('tgl1', '').strip()
        tgl2 = request.GET.get('tgl2', '').strip()
        supplier = request.GET.get('supplier', '').strip()
        search_val = request.GET.get('search', '').strip()

        with connection.cursor() as cursor:
            # 1. Query List Customer untuk dropdown filter
            cursor.execute("""
                SELECT id_supp, nm_supp 
                FROM tb_supp 
                WHERE (jenis = 'Customer' OR jenis IS NULL) AND nm_supp <> 'Terhapus' 
                ORDER BY nm_supp ASC
            """)
            suppliers = [{'id_supp': row[0], 'nm_supp': row[1]} for row in cursor.fetchall()]

            # Build SQL Where condition for Customers
            supp_where = ["(c.jenis = 'Customer' OR c.jenis IS NULL)", "c.nm_supp <> 'Terhapus'"]
            supp_params = []

            if supplier and supplier.lower() != 'all':
                supp_where.append("(c.nm_supp = %s OR c.id_supp = %s)")
                supp_params.extend([supplier, supplier])

            if search_val:
                supp_where.append("(c.nm_supp LIKE %s OR c.id_supp LIKE %s)")
                supp_params.extend([f"%{search_val}%", f"%{search_val}%"])

            supp_where_sql = " WHERE " + " AND ".join(supp_where)

            # Query customers with debt
            customer_query = f"""
                SELECT c.id_supp, c.nm_supp
                FROM tb_supp c
                {supp_where_sql}
                ORDER BY c.nm_supp ASC
            """
            cursor.execute(customer_query, supp_params)
            cust_rows = cursor.fetchall()

            if not cust_rows:
                return Response({
                    'status': True,
                    'suppliers': suppliers,
                    'grand_total_belanja': 0.0,
                    'grand_total_sudah_bayar': 0.0,
                    'grand_total': 0.0,
                    'total_count': 0,
                    'data': []
                }, status=status.HTTP_200_OK)

            result_list = []
            grand_total_belanja = 0.0
            grand_total_sudah_bayar = 0.0
            grand_total_sisa = 0.0

            for cust in cust_rows:
                id_supp = cust[0]
                nm_supp = cust[1] or 'Customer'

                # Query SO1 total & sisa hutang for this customer
                so_where = ["s.status <> '4'", "s.id_customer = %s"]
                so_params = [id_supp]

                if tgl1:
                    so_where.append("s.tgl_so >= %s")
                    so_params.append(tgl1)
                if tgl2:
                    so_where.append("s.tgl_so <= %s")
                    so_params.append(tgl2)

                so_where_sql = " WHERE " + " AND ".join(so_where)

                cursor.execute(f"""
                    SELECT COALESCE(SUM(s.net_total + (s.net_total * s.ppn_persen / 100)), 0) as total_belanja,
                           COALESCE(SUM(s.hutang), 0) as total_hutang
                    FROM so1 s
                    {so_where_sql}
                """, so_params)
                so_summary = cursor.fetchone()
                total_belanja = float(so_summary[0] or 0)
                total_sisa = float(so_summary[1] or 0)

                # Skip customers with zero debt if no specific date/search filter is applied
                if total_sisa == 0 and not (tgl1 or tgl2 or search_val or (supplier and supplier.lower() != 'all')):
                    continue

                # Query AR sudah_bayar for this customer
                ar_where = ["a.id_supp = %s"]
                ar_params = [id_supp]
                if tgl1:
                    ar_where.append("a.tgl_bayar >= %s")
                    ar_params.append(tgl1)
                if tgl2:
                    ar_where.append("a.tgl_bayar <= %s")
                    ar_params.append(tgl2)

                cursor.execute(f"""
                    SELECT COALESCE(SUM(a.sudah_bayar), 0)
                    FROM ar a
                    WHERE {" AND ".join(ar_where)}
                """, ar_params)
                ar_row = cursor.fetchone()
                sudah_bayar = float(ar_row[0] or 0)

                # Jika total_belanja - total_sisa bernilai positif dan sudah_bayar 0 (dari ar), gunakan perkiraan dari total_belanja - sisa
                if sudah_bayar == 0 and total_belanja > total_sisa:
                    sudah_bayar = total_belanja - total_sisa

                # Query active SO invoices for detail dropdown
                cursor.execute(f"""
                    SELECT s.id_so1, s.tgl_so, s.tgl_tempo, 
                           (s.net_total + (s.net_total * s.ppn_persen / 100)) as net_total,
                           s.sudah_bayar, s.hutang
                    FROM so1 s
                    {so_where_sql} AND s.hutang > 0
                    ORDER BY s.tgl_so DESC
                """, so_params)
                inv_rows = cursor.fetchall()

                invoices = []
                for inv in inv_rows:
                    invoices.append({
                        'id_so1': inv[0],
                        'tgl_so': str(inv[1]) if inv[1] else '',
                        'tgl_tempo': str(inv[2]) if inv[2] else '',
                        'net_total': float(inv[3] or 0),
                        'sudah_bayar': float(inv[4] or 0),
                        'sisa': float(inv[5] or 0)
                    })

                grand_total_belanja += total_belanja
                grand_total_sudah_bayar += sudah_bayar
                grand_total_sisa += total_sisa

                result_list.append({
                    'id_customer': id_supp,
                    'nm_supp': nm_supp,
                    'total_belanja': total_belanja,
                    'sudah_bayar': sudah_bayar,
                    'sisa': total_sisa,
                    'invoices': invoices
                })

        return Response({
            'status': True,
            'suppliers': suppliers,
            'grand_total_belanja': grand_total_belanja,
            'grand_total_sudah_bayar': grand_total_sudah_bayar,
            'grand_total': grand_total_sisa,
            'total_count': len(result_list),
            'data': result_list
        }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({
            'status': False,
            'message': f'Gagal mengambil laporan piutang customer: {str(e)}'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
