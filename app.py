from flask import Flask, request, jsonify, send_file
from flask_cors import CORS
import pandas as pd
import pulp
import os

app = Flask(__name__, static_folder='', static_url_path='')
CORS(app) # Allow frontend to communicate with backend

@app.route('/')
def home():
    return send_file('index.html')

@app.route('/process', methods=['POST'])
def process_file():
    if 'file' not in request.files:
        return jsonify({'error': 'File Excel tidak ditemukan'}), 400
    
    file = request.files['file']
    target_str = request.form.get('target', '159651893.98')
    
    try:
        target_float = float(target_str)
    except ValueError:
        return jsonify({'error': 'Target nominal tidak valid'}), 400

    target_cents = round(target_float * 100)

    try:
        df = pd.read_excel(file)
        col_doc = df.columns[-2] # Doc No
        col_amt = df.columns[-1] # Amount
        values = pd.to_numeric(df[col_amt], errors='coerce').dropna()
    except Exception as e:
        return jsonify({'error': f'Error saat membaca Excel: {str(e)}'}), 400

    items = []
    for idx, val in values.items():
        doc_no = str(df.loc[idx, col_doc]) if pd.notna(df.loc[idx, col_doc]) else f"Baris {idx+2}"
        items.append({
            'index': int(idx),
            'row': int(idx + 2),
            'doc_no': doc_no,
            'value_float': float(val),
            'value_cents': int(round(val * 100))
        })

    try:
        prob = pulp.LpProblem("ClosestSubsetSum", pulp.LpMinimize)
        x = [pulp.LpVariable(f"x_{i}", cat="Binary") for i in range(len(items))]
        error_plus = pulp.LpVariable("error_plus", lowBound=0, cat="Continuous")
        error_minus = pulp.LpVariable("error_minus", lowBound=0, cat="Continuous")
        
        prob += error_plus + error_minus, "Minimize Error"
        prob += pulp.lpSum([x[i] * items[i]['value_cents'] for i in range(len(items))]) + error_plus - error_minus == target_cents
        
        prob.solve(pulp.PULP_CBC_CMD(msg=0, timeLimit=120)) # Mengembalikan batas waktu menjadi 120 detik seperti script asli
        
        if pulp.LpStatus[prob.status] in ['Optimal', 'Not Solved', 'Feasible']:
            result = [items[i] for i, var in enumerate(x) if var.varValue == 1]
            diff = (error_plus.varValue or 0) + (error_minus.varValue or 0)
            
            # Buat file export
            indices = [item['index'] for item in result]
            all_doc = df.loc[1:, col_doc].reset_index(drop=True)
            all_amt = df.loc[1:, col_amt].reset_index(drop=True)
            sel_doc = df.loc[indices, col_doc].reset_index(drop=True)
            sel_amt = df.loc[indices, col_amt].reset_index(drop=True)
            
            df_export = pd.DataFrame()
            df_export['Semua Data - Doc. No.'] = all_doc
            df_export['Semua Data - Amount'] = all_amt
            df_export[' '] = '' 
            df_export['Hasil Jawaban - Doc. No.'] = sel_doc
            df_export['Hasil Jawaban - Amount'] = sel_amt
            df_export['Target Angka'] = pd.Series([target_float])
            
            export_path = "hasil_kombinasi_invoice.xlsx"
            df_export.to_excel(export_path, index=False)
            
            return jsonify({
                'status': 'success',
                'diff': diff / 100,
                'total_found': len(result),
                'results': result
            })
        else:
            return jsonify({'error': 'Tidak dapat menemukan solusi kombinasi.'}), 400
            
    except Exception as e:
         return jsonify({'error': f'Error saat proses optimasi: {str(e)}'}), 500

@app.route('/download', methods=['GET'])
def download():
    path = "hasil_kombinasi_invoice.xlsx"
    if os.path.exists(path):
        return send_file(path, as_attachment=True)
    return "File not found", 404

if __name__ == '__main__':
    app.run(port=5000, debug=True)
