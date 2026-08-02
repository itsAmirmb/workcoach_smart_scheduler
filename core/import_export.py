"""
import_export.py
────────────────
Export and import tasks and settings for WorkCoach.
"""

import json
from datetime import datetime
from PyQt5.QtWidgets import QFileDialog, QMessageBox, QProgressDialog
from PyQt5.QtCore import Qt

def export_data(db, parent=None) -> bool:
    """Export all tasks and current config to a JSON file."""
    tasks = db.get_all_tasks()
    config = db.get_config()
    
    # Remove large binary-like fields if any (just to be safe)
    safe_config = {k: v for k, v in config.items() if not k.endswith("_path")}
    
    export_data = {
        "version": "1.0",
        "exported_at": datetime.now().isoformat(),
        "tasks": tasks,
        "config": safe_config
    }
    
    file_path, _ = QFileDialog.getSaveFileName(
        parent, "Export WorkCoach Data", "", "JSON Files (*.json)"
    )
    if not file_path:
        return False
    
    try:
        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(export_data, f, ensure_ascii=False, indent=2)
        QMessageBox.information(parent, "Export", f"Data exported successfully to:\n{file_path}")
        return True
    except Exception as e:
        QMessageBox.critical(parent, "Export Error", f"Failed to export data:\n{str(e)}")
        return False


def import_data(db, parent=None) -> bool:
    """Import tasks and config from a JSON file with user choice (replace/merge)."""
    file_path, _ = QFileDialog.getOpenFileName(
        parent, "Import WorkCoach Data", "", "JSON Files (*.json)"
    )
    if not file_path:
        return False
    
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        QMessageBox.critical(parent, "Import Error", f"Could not read file:\n{str(e)}")
        return False
    
    if "tasks" not in data or "config" not in data:
        QMessageBox.warning(parent, "Invalid Format", "The selected file is not a valid WorkCoach export.")
        return False
    
    # Ask user what to do
    msg = QMessageBox(parent)
    msg.setWindowTitle("Import Options")
    msg.setText("How would you like to import?")
    btn_replace = msg.addButton("Replace All", QMessageBox.ActionRole)
    btn_merge = msg.addButton("Merge (keep existing)", QMessageBox.ActionRole)
    btn_cancel = msg.addButton("Cancel", QMessageBox.RejectRole)
    msg.setDefaultButton(btn_merge)
    msg.exec_()
    
    choice = msg.clickedButton()
    if choice == btn_cancel:
        return False
    
    # Show progress (optional)
    progress = QProgressDialog("Importing...", "Cancel", 0, 100, parent)
    progress.setWindowModality(Qt.WindowModal)
    progress.setMinimumDuration(500)
    progress.setValue(10)
    
    # Settings that should NOT be overwritten (workspace‑specific)
    preserve_keys = ["widget_position", "mini_widget_position", "setup_completed"]
    
    try:
        if choice == btn_replace:
            # Clear all existing tasks
            for task in db.get_all_tasks():
                db.delete_task(task["id"])
            
            # Import new tasks
            for task in data["tasks"]:
                task_copy = task.copy()
                task_copy.pop("id", None)
                task_copy.pop("created_at", None)
                task_copy.pop("updated_at", None)
                task_copy.pop("completed_at", None)
                
                # Only fields that add_task() accepts
                allowed_fields = ["title", "estimated_minutes", "priority", "deadline",
                                  "category", "notes", "excluded"]
                task_params = {k: v for k, v in task_copy.items() if k in allowed_fields}
                
                new_task = db.add_task(**task_params)
                
                # Restore status / progress if present
                if "status" in task_copy and task_copy["status"] != "todo":
                    db.update_task(new_task["id"], status=task_copy["status"])
                if "progress_percent" in task_copy and task_copy["progress_percent"] > 0:
                    db.update_task(new_task["id"], progress_percent=task_copy["progress_percent"])
                if "actual_minutes" in task_copy and task_copy["actual_minutes"] > 0:
                    db.update_task(new_task["id"], actual_minutes=task_copy["actual_minutes"])
            
            # Replace config, but keep workspace‑specific keys
            current_config = db.get_config()
            new_config = data["config"]
            for key in preserve_keys:
                if key in current_config:
                    new_config[key] = current_config[key]
            db.update_config(**new_config)
            
        elif choice == btn_merge:
            # Merge tasks: add all imported tasks as new (no deletion)
            for task in data["tasks"]:
                task_copy = task.copy()
                task_copy.pop("id", None)
                task_copy.pop("created_at", None)
                task_copy.pop("updated_at", None)
                task_copy.pop("completed_at", None)
                
                allowed_fields = ["title", "estimated_minutes", "priority", "deadline",
                                  "category", "notes", "excluded"]
                task_params = {k: v for k, v in task_copy.items() if k in allowed_fields}
                
                new_task = db.add_task(**task_params)
                
                if "status" in task_copy and task_copy["status"] != "todo":
                    db.update_task(new_task["id"], status=task_copy["status"])
                if "progress_percent" in task_copy and task_copy["progress_percent"] > 0:
                    db.update_task(new_task["id"], progress_percent=task_copy["progress_percent"])
                if "actual_minutes" in task_copy and task_copy["actual_minutes"] > 0:
                    db.update_task(new_task["id"], actual_minutes=task_copy["actual_minutes"])
            
            # Merge config: add/update non‑preserved keys
            cfg = db.get_config()
            for key, value in data["config"].items():
                if key not in preserve_keys:
                    cfg[key] = value
            db.update_config(**cfg)
        
        progress.setValue(100)
        QMessageBox.information(parent, "Import", "Data imported successfully!")
        return True
        
    except Exception as e:
        QMessageBox.critical(parent, "Import Error", f"Failed to import:\n{str(e)}")
        return False
    finally:
        progress.close()