#!/usr/bin/env python3
"""
钉钉合规检查后端服务
提供 H5 访谈表单和完整的合规检查流程
"""

import os
import sys
import uuid
from datetime import datetime
from dotenv import load_dotenv
from flask import Flask, render_template, request, jsonify, url_for
from threading import Thread

load_dotenv()

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from src.dingtalk.enterprise import DingTalkEnterpriseClient
from src.graph.workflow import create_checklist_and_run
from src.state.models import BusinessMode, BusinessType
from src.database.db import init_db, get_session
from src.database.crud import CRUDOperations
from src.database.models import CheckReport as DBReport


app = Flask(__name__)

sender = DingTalkEnterpriseClient()


def run_compliance_check_in_background(check_id, user_id):
    """在后台运行合规检查"""
    try:
        with get_session() as session:
            db_report = CRUDOperations.get_report(session, check_id)
            
            if not db_report:
                return
            
            print(f"[INFO] 开始运行合规检查 (ID: {check_id})")
            
            business_mode = BusinessMode(db_report.business_mode)
            business_type = BusinessType(db_report.business_type)
            
            from src.graph.workflow import run_compliance_check
            
            result = run_compliance_check(
                business_type=db_report.business_type,
                check_id=check_id,
                use_conditional=True,
                collector_name='web',
                save_to_db=True,
                business_mode=db_report.business_mode
            )
            
            print(f"[INFO] 合规检查完成")
            
            db_report.status = 'completed'
            
            report_link = url_for('view_report', check_id=check_id, _external=True)
            
            try:
                final_report = db_report.to_report()
                sender.send_report_card(user_id, final_report, report_link)
            except Exception as e:
                print(f"[WARNING] 发送报告卡片失败: {e}")
                sender.send_single_text_message(user_id, f"✅ 合规检查已完成，请查看详情。")
                
    except Exception as e:
        print(f"后台检查失败: {e}")
        import traceback
        traceback.print_exc()
        with get_session() as session:
            db_report = CRUDOperations.get_report(session, check_id)
            if db_report:
                db_report.status = 'failed'


@app.route('/')
def index():
    return '合规检查服务运行中'


@app.route('/interview/<check_id>')
def show_interview_form(check_id):
    """显示访谈表单"""
    with get_session() as session:
        db_report = CRUDOperations.get_report(session, check_id)
        
        if not db_report:
            return "检查记录不存在", 404
        
        return render_template(
            'interview_form.html',
            check_id=check_id,
            business_mode=db_report.business_mode,
            business_type=db_report.business_type
        )


@app.route('/report/<check_id>')
def view_report(check_id):
    """查看报告"""
    with get_session() as session:
        db_report = CRUDOperations.get_report(session, check_id)
        
        if not db_report:
            return "报告不存在", 404
        
        from src.exporters.markdown import export_to_markdown
        markdown_content = export_to_markdown(db_report.to_report())
        
        return f"<pre>{markdown_content}</pre>"


@app.route('/api/check/<check_id>', methods=['GET'])
def get_check(check_id):
    """获取检查信息"""
    with get_session() as session:
        db_report = CRUDOperations.get_report(session, check_id)
        
        if not db_report:
            return jsonify({'success': False, 'message': '记录不存在'}), 404
        
        return jsonify({
            'success': True,
            'checklist': {
                'interview_questions': db_report.interview_questions or [],
                'document_checklist': db_report.document_list or []
            },
            'interview_records': db_report.interview_records or [],
            'document_summaries': db_report.document_summaries or []
        })


@app.route('/api/check/<check_id>/draft', methods=['POST'])
def save_draft(check_id):
    """保存草稿"""
    data = request.json
    
    with get_session() as session:
        db_report = CRUDOperations.get_report(session, check_id)
        
        if not db_report:
            return jsonify({'success': False, 'message': '记录不存在'}), 404
        
        if 'interview_answers' in data:
            questions = db_report.interview_questions or []
            records = []
            for i, answer in enumerate(data['interview_answers']):
                if i < len(questions):
                    records.append({
                        'question': questions[i]['question'],
                        'answer': answer,
                        'interviewee': '用户'
                    })
            db_report.interview_records = records
        
        if 'document_answers' in data:
            docs = db_report.document_list or []
            summaries = []
            for i, summary in enumerate(data['document_answers']):
                if i < len(docs):
                    summaries.append({
                        'document': docs[i]['document'],
                        'summary': summary
                    })
            db_report.document_summaries = summaries
        
        db_report.status = 'draft_saved'
        
        return jsonify({'success': True})


@app.route('/api/check/<check_id>/submit', methods=['POST'])
def submit_interview(check_id):
    """提交访谈并触发后续流程"""
    data = request.json
    
    with get_session() as session:
        db_report = CRUDOperations.get_report(session, check_id)
        
        if not db_report:
            return jsonify({'success': False, 'message': '记录不存在'}), 404
        
        if 'interview_answers' in data:
            questions = db_report.interview_questions or []
            records = []
            for i, answer in enumerate(data['interview_answers']):
                if i < len(questions):
                    records.append({
                        'question': questions[i]['question'],
                        'answer': answer,
                        'interviewee': '用户'
                    })
            db_report.interview_records = records
        
        if 'document_answers' in data:
            docs = db_report.document_list or []
            summaries = []
            for i, summary in enumerate(data['document_answers']):
                if i < len(docs):
                    summaries.append({
                        'document': docs[i]['document'],
                        'summary': summary
                    })
            db_report.document_summaries = summaries
        
        db_report.status = 'interview_submitted'
        
        user_id = db_report.created_by
        
        Thread(
            target=run_compliance_check_in_background,
            args=(check_id, user_id),
            daemon=True
        ).start()
        
        return jsonify({'success': True})


@app.route('/api/check/start', methods=['POST'])
def start_check():
    """启动新的合规检查"""
    data = request.json
    user_id = data.get('user_id')
    business_mode_str = data.get('business_mode', '菜鸟')
    business_type_str = data.get('business_type', '采购管理')
    
    check_id = str(uuid.uuid4())
    
    business_mode = BusinessMode(business_mode_str)
    business_type = BusinessType(business_type_str)
    
    print(f"[INFO] 开始创建合规检查 (ID: {check_id})")
    
    with get_session() as session:
        db_report = DBReport(
            id=check_id,
            business_mode=business_mode.value,
            business_type=business_type.value,
            created_at=datetime.utcnow(),
            created_by=user_id,
            status='checklist_generating'
        )
        session.add(db_report)
        session.commit()
        
        # 先运行 checklist 生成
        print(f"[INFO] 正在生成访谈清单...")
        from src.agents.checklist_agent import checklist_node
        from src.state import ComplianceCheckState
        
        initial_state = ComplianceCheckState(
            business_type=business_type.value,
            check_id=check_id,
            business_mode=business_mode.value
        )
        
        checklist_result = checklist_node(initial_state)
        
        interview_checklist = checklist_result.get('interview_checklist', [])
        document_checklist = checklist_result.get('document_checklist', [])
        
        print(f"[INFO] 访谈清单生成完成，共 {len(interview_checklist)} 个问题")
        
        db_report.interview_questions = interview_checklist
        db_report.document_list = document_checklist
        db_report.status = 'waiting_for_interview'
        
        form_url = url_for('show_interview_form', check_id=check_id, _external=True)
        
        print(f"[INFO] 发送访谈卡片给用户 {user_id}")
        sender.send_interview_card(user_id, form_url, business_mode_str, business_type_str)
        
        return jsonify({
            'success': True,
            'check_id': check_id,
            'form_url': form_url
        })


@app.route('/webhook', methods=['POST'])
def webhook():
    """接收钉钉消息（占位，暂时不实现）"""
    return 'OK'


if __name__ == '__main__':
    init_db()
    print("🚀 合规检查服务启动中...")
    app.run(host='0.0.0.0', port=5000, debug=True)
