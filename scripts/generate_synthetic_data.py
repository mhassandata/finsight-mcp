import random
from datetime import date, datetime, time, timedelta
from getpass import getpass
from decimal import Decimal
import psycopg

R = random.Random(42)
END = date(2026, 11, 30)
START = END - timedelta(days=29)
CUSTOMERS = 1000
LOANS = 5000

def money(cents):
    return Decimal(cents) / 100

def main():
    password = getpass('PostgreSQL password: ')
    with psycopg.connect(host='localhost', port=5433, dbname='finsight_db', user='postgres', password=password) as conn:
        with conn.cursor() as cur:
            tables = ['dim_customer','dim_product','fact_loans','fact_repayments','fact_loan_snapshot']
            cur.execute('LOCK TABLE ' + ', '.join('lending.' + t for t in tables) + ' IN SHARE ROW EXCLUSIVE MODE')
            for t in tables:
                cur.execute(f'SELECT EXISTS (SELECT 1 FROM lending.{t})')
                if cur.fetchone()[0]:
                    raise RuntimeError(f'{t} is not empty. No data inserted; existing data preserved.')
            def load(table, columns, rows):
                with cur.copy(f'COPY lending.{table} ({columns}) FROM STDIN') as copy:
                    for row in rows:
                        copy.write_row(row)
                print(f'{table}: {len(rows):,} rows staged')
            cities = [('Islamabad','ICT'),('Rawalpindi','Punjab'),('Lahore','Punjab'),('Karachi','Sindh'),('Gilgit','GB'),('Peshawar','KP')]
            customers = []
            for i in range(1,CUSTOMERS+1):
                city, region = R.choice(cities)
                customers.append((i,city,region,R.choice(['Mass','Emerging','Premium']),START-timedelta(days=R.randint(180,1000))))
            products = [(1,'Nano Loan',14,'PKR'),(2,'Consumer Loan',30,'PKR'),(3,'Micro Loan',60,'PKR')]
            loans, repayments, snapshots = [], [], []
            for i in range(1,LOANS+1):
                customer = R.randint(1,CUSTOMERS)
                product = R.choice(products)
                issued = START + timedelta(days=R.randint(-90,29))
                due = issued + timedelta(days=product[2])
                principal = R.randint(5,100)*10000
                fee = principal * 10 // 100
                loans.append((i,customer,product[0],datetime.combine(issued,time(9)),due,money(principal),money(fee),R.choice(['App','USSD'])))
                behavior = R.choices(['timely','late','partial','none'],[55,25,12,8])[0]
                events = []
                if behavior != 'none':
                    parts = R.choice([1,2,3,4])
                    target_p = principal if behavior != 'partial' else principal//2
                    target_f = fee if behavior != 'partial' else fee//2
                    finish = due + timedelta(days=R.randint(1,30) if behavior=='late' else 0)
                    for k in range(1,parts+1):
                        pay_day = issued + timedelta(days=max(1,(finish-issued).days*k//parts))
                        p = target_p*k//parts-target_p*(k-1)//parts
                        f = target_f*k//parts-target_f*(k-1)//parts
                        if pay_day <= END:
                            events.append((pay_day,p,f))
                            repayments.append((len(repayments)+1,i,datetime.combine(pay_day,time(12)),money(p),money(f),R.choice(['App','USSD','Agent'])))
                bp,bf = principal,fee
                close = None
                cursor = 0
                day = issued
                while day <= END:
                    while cursor < len(events) and events[cursor][0] <= day:
                        _,p,f = events[cursor]
                        bp -= p; bf -= f; cursor += 1
                    if bp == 0 and bf == 0 and close is None:
                        close = day
                    if day >= START:
                        snapshots.append((day,i,'closed' if close else 'open',money(bp),money(bf),0 if close else max(0,(day-due).days),((close or day)-issued).days))
                    day += timedelta(days=1)
            load('dim_customer','customer_id,city,region,customer_segment,registration_date',customers)
            load('dim_product','product_id,product_name,tenure_days,currency_code',products)
            load('fact_loans','loan_id,customer_id,product_id,loan_datetime,due_date,disbursement_amount,applied_fee,disbursement_channel',loans)
            load('fact_repayments','repayment_id,loan_id,repayment_datetime,principal_collection,fee_collection,payment_channel',repayments)
            load('fact_loan_snapshot','report_date,loan_id,loan_status,outstanding_principal,outstanding_fee,days_past_due,portfolio_days',snapshots)
            for table, col in [('dim_customer','customer_id'),('dim_product','product_id'),('fact_loans','loan_id'),('fact_repayments','repayment_id')]:
                cur.execute(f'SELECT setval(pg_get_serial_sequence(%s,%s), MAX({col})) FROM lending.{table}', ('lending.'+table,col))
            cur.execute('''SELECT count(*) FROM lending.fact_loan_snapshot s JOIN lending.fact_loans l USING (loan_id) LEFT JOIN LATERAL (SELECT COALESCE(sum(principal_collection),0) p, COALESCE(sum(fee_collection),0) f FROM lending.fact_repayments r WHERE r.loan_id=s.loan_id AND r.repayment_datetime < s.report_date + 1) r ON true WHERE s.report_date=%s AND (s.outstanding_principal <> l.disbursement_amount-r.p OR s.outstanding_fee <> l.applied_fee-r.f)''',(END,))
            if cur.fetchone()[0]:
                raise RuntimeError('Balance validation failed')
    print('Committed successfully. Final-day balances reconciled.')

if __name__ == '__main__':
    main()
