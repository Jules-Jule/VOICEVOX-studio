# -*- coding: utf-8 -*-
"""
auto_save.py — Hệ thống tự động lưu state để phục hồi sau sự cố.
Lưu tối đa N file gần nhất (mặc định 2) vào thư mục .autosave/
Mỗi file chứa: timestamp, original_file, table_data, line_settings, ui_state
"""
import json
import os
import time
from datetime import datetime


class AutoSaveManager:
    def __init__(self, app_dir=None, max_files=2):
        self.app_dir = app_dir or os.path.dirname(os.path.abspath(__file__))
        self.save_dir = os.path.join(self.app_dir, ".autosave")
        self.max_files = max_files
        self.config_file = os.path.join(self.save_dir, "config.json")
        self.current_session_id = None
        
        os.makedirs(self.save_dir, exist_ok=True)
        self._load_config()
    
    def _load_config(self):
        """Load cấu hình (max_files)."""
        if os.path.exists(self.config_file):
            try:
                with open(self.config_file, 'r', encoding='utf-8') as f:
                    cfg = json.load(f)
                    self.max_files = cfg.get('max_files', self.max_files)
            except Exception:
                pass
    
    def save_config(self):
        """Lưu cấu hình."""
        try:
            with open(self.config_file, 'w', encoding='utf-8') as f:
                json.dump({'max_files': self.max_files}, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"[AutoSave] Lỗi lưu config: {e}")
    
    def save_session(self, session_data):
        """
        Lưu session hiện tại.
        session_data: dict chứa {
            'original_file': str,
            'table_data': list of dict (mỗi dòng),
            'line_settings': dict {row_idx: {pitch, intonation, volume}},
            'ui_state': dict (slider values, filters, etc.)
        }
        """
        try:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            session_id = f"session_{timestamp}.json"
            session_path = os.path.join(self.save_dir, session_id)
            
            data = {
                'session_id': session_id,
                'timestamp': time.time(),
                'timestamp_str': datetime.now().isoformat(),
                'original_file': session_data.get('original_file', ''),
                'table_data': session_data.get('table_data', []),
                'line_settings': session_data.get('line_settings', {}),
                'ui_state': session_data.get('ui_state', {}),
            }
            
            # Ghi tạm rồi rename (atomic write - tránh hỏng file khi mất điện)
            tmp_path = session_path + ".tmp"
            with open(tmp_path, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(tmp_path, session_path)
            
            self.current_session_id = session_id
            self._cleanup_old_sessions()
            
            return session_path
        except Exception as e:
            print(f"[AutoSave] Lỗi lưu session: {e}")
            return None
    
    def _cleanup_old_sessions(self):
        """Xóa các session cũ, chỉ giữ lại max_files gần nhất."""
        try:
            files = []
            for f in os.listdir(self.save_dir):
                if f.startswith("session_") and f.endswith(".json"):
                    path = os.path.join(self.save_dir, f)
                    files.append((path, os.path.getmtime(path)))
            
            files.sort(key=lambda x: x[1], reverse=True)
            
            # Giữ lại max_files gần nhất
            for path, _ in files[self.max_files:]:
                try:
                    os.remove(path)
                except OSError:
                    pass
        except Exception as e:
            print(f"[AutoSave] Lỗi cleanup: {e}")
    
    def list_sessions(self):
        """
        Trả về list các session có thể phục hồi, sắp xếp mới nhất trước.
        Mỗi item: {session_id, timestamp_str, original_file, path}
        """
        sessions = []
        try:
            for f in os.listdir(self.save_dir):
                if f.startswith("session_") and f.endswith(".json"):
                    path = os.path.join(self.save_dir, f)
                    try:
                        with open(path, 'r', encoding='utf-8') as file:
                            data = json.load(file)
                            sessions.append({
                                'session_id': data.get('session_id', f),
                                'timestamp_str': data.get('timestamp_str', ''),
                                'timestamp': data.get('timestamp', 0),
                                'original_file': data.get('original_file', ''),
                                'path': path,
                            })
                    except Exception:
                        pass
        except Exception as e:
            print(f"[AutoSave] Lỗi list sessions: {e}")
        
        sessions.sort(key=lambda x: x['timestamp'], reverse=True)
        return sessions
    
    def load_session(self, session_id):
        """Load session theo ID. Trả về dict hoặc None."""
        path = os.path.join(self.save_dir, session_id)
        if not os.path.exists(path):
            return None
        try:
            with open(path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            print(f"[AutoSave] Lỗi load session: {e}")
            return None
    
    def delete_session(self, session_id):
        """Xóa session."""
        path = os.path.join(self.save_dir, session_id)
        try:
            if os.path.exists(path):
                os.remove(path)
        except Exception as e:
            print(f"[AutoSave] Lỗi xóa session: {e}")
    
    def clear_all(self):
        """Xóa tất cả sessions."""
        try:
            for f in os.listdir(self.save_dir):
                if f.startswith("session_") and f.endswith(".json"):
                    try:
                        os.remove(os.path.join(self.save_dir, f))
                    except OSError:
                        pass
        except Exception as e:
            print(f"[AutoSave] Lỗi clear all: {e}")