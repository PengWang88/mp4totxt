import json
import os
import sys
from pathlib import Path

from PySide6.QtCore import QProcess, QThread, Qt, Signal
from PySide6.QtGui import QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFileDialog,
                               QHBoxLayout, QLabel, QLineEdit, QMainWindow,
                               QMenu, QMessageBox, QProgressBar, QProgressDialog,
                               QPushButton, QTableWidget, QTableWidgetItem,
                               QTextEdit, QVBoxLayout, QWidget)

from app.core.config import MODELS, ROOT
from app.core.download import ensure_models, models_ready
from app.core.media import probe

MEDIA_EXTS = {".mp4", ".mkv", ".mov", ".avi", ".flv", ".ts", ".webm",
              ".m4v", ".wmv", ".mpg", ".mpeg", ".rmvb",
              ".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus",
              ".wma", ".amr", ".aiff", ".aif", ".ape", ".mka"}
CONFIG_PATH = ROOT / "config.json"
PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"
WORKER = ROOT / "scripts" / "worker.py"


def fmt_duration(sec):
    try:
        sec = int(round(float(sec)))
    except Exception:
        return ""
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    if h:
        return "%d:%02d:%02d" % (h, m, s)
    return "%d:%02d" % (m, s)


def fmt_time(sec):
    try:
        sec = max(0, int(round(float(sec))))
    except Exception:
        return "00:00:00"
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return "%02d:%02d:%02d" % (h, m, s)


def parse_time(text):
    text = (text or "").strip()
    if not text:
        return None
    parts = text.split(":")
    if len(parts) > 3:
        raise ValueError("时间格式应为 时:分:秒")
    try:
        nums = [float(p) for p in parts]
    except ValueError:
        raise ValueError("时间只能包含数字和冒号")
    if any(n < 0 for n in nums):
        raise ValueError("时间不能为负数")
    if len(nums) == 3:
        h, m, s = nums
    elif len(nums) == 2:
        h, m, s = 0, nums[0], nums[1]
    else:
        h, m, s = 0, 0, nums[0]
    if m >= 60 or s >= 60:
        raise ValueError("分钟和秒必须小于 60")
    return h * 3600 + m * 60 + s


class DropArea(QLabel):
    filesDropped = Signal(list)

    def __init__(self):
        super().__init__("把视频、音频或文件夹拖到这里\n"
                         "mp4 / mkv / mov / mp3 / wav / m4a / flac / aac")
        self.setAlignment(Qt.AlignCenter)
        self.setAcceptDrops(True)
        self.setMinimumHeight(96)
        self.setStyleSheet(
            "QLabel { border: 2px dashed #8a8a8a; border-radius: 10px;"
            " color: #666; font-size: 14px; background: #fafafa; }")

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = []
        for url in event.mimeData().urls():
            p = Path(url.toLocalFile())
            if p.is_dir():
                paths.extend(str(x) for x in sorted(p.rglob("*"))
                             if x.is_file() and x.suffix.lower() in MEDIA_EXTS)
            elif p.is_file() and p.suffix.lower() in MEDIA_EXTS:
                paths.append(str(p))
        if paths:
            self.filesDropped.emit(paths)


class ModelDownloadThread(QThread):
    progress = Signal(str, int, int)
    ok = Signal()
    fail = Signal(str)

    def run(self):
        try:
            ensure_models(str(MODELS), lambda m, d, t: self.progress.emit(m, d, t))
            self.ok.emit()
        except Exception as exc:
            self.fail.emit(str(exc))


class JobRunner(QProcess):
    progress = Signal(dict)
    done = Signal(dict)
    failed = Signal(str)

    def __init__(self, video, out, model, start=0.0, end=None, relative=False):
        super().__init__()
        self._buf = ""
        self._done_obj = None
        self._error = None
        self._cancelled = False
        args = [str(WORKER), str(video), "--out", str(out), "--model", model]
        if start and start > 0:
            args += ["--start", "%.3f" % start]
        if end is not None:
            args += ["--end", "%.3f" % end]
        if relative:
            args.append("--relative")
        self.setProgram(str(PYTHON))
        self.setArguments(args)
        self.setWorkingDirectory(str(ROOT))
        env = self.processEnvironment()
        env.insert("PYTHONIOENCODING", "utf-8")
        self.setProcessEnvironment(env)
        self.readyReadStandardOutput.connect(self._read_stdout)
        self.finished.connect(self._on_finished)

    def _read_stdout(self):
        data = bytes(self.readAllStandardOutput()).decode("utf-8", "replace")
        self._buf += data
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                obj = json.loads(line)
            except Exception:
                continue
            event = obj.get("event")
            if event == "progress":
                self.progress.emit(obj)
            elif event == "done":
                self._done_obj = obj
            elif event == "error":
                self._error = obj.get("message") or "unknown error"

    def cancel(self):
        self._cancelled = True
        self.kill()

    def _on_finished(self, code, status):
        if self._cancelled:
            return
        if self._error:
            self.failed.emit(self._error)
            return
        if code == 0 and self._done_obj is not None:
            self.done.emit(self._done_obj)
            return
        err = bytes(self.readAllStandardError()).decode("utf-8", "replace")[-800:]
        self.failed.emit("进程退出码 %s\n%s" % (code, err))


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("音视频转字幕 · Qwen3-ASR")
        self.resize(1120, 800)
        self.queue = []
        self.runner = None
        self.current_job = None
        self.download_thread = None
        self._building = False
        self._build_ui()
        self._load_config()
        self._update_buttons()

    def _build_ui(self):
        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)

        self.drop = DropArea()
        self.drop.filesDropped.connect(self.add_files)
        layout.addWidget(self.drop)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["文件", "时长", "开始", "结束", "状态", "进度"])
        self.table.horizontalHeader().setStretchLastSection(False)
        self.table.setColumnWidth(0, 480)
        self.table.setColumnWidth(1, 75)
        self.table.setColumnWidth(2, 95)
        self.table.setColumnWidth(3, 95)
        self.table.setColumnWidth(4, 90)
        self.table.setColumnWidth(5, 130)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.ExtendedSelection)
        self.table.setEditTriggers(QTableWidget.DoubleClicked | QTableWidget.EditKeyPressed)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_menu)
        self.table.itemSelectionChanged.connect(self._update_buttons)
        layout.addWidget(self.table, 3)

        settings = QHBoxLayout()
        settings.addWidget(QLabel("输出目录"))
        self.output_edit = QLineEdit()
        self.output_edit.setPlaceholderText("留空则与源文件同目录")
        settings.addWidget(self.output_edit, 2)
        browse = QPushButton("浏览…")
        browse.clicked.connect(self._browse_output)
        settings.addWidget(browse)
        settings.addSpacing(12)
        settings.addWidget(QLabel("模型"))
        self.model_combo = QComboBox()
        self.model_combo.addItem("自动（1.7B，显存不足降 0.6B）", "1.7B")
        self.model_combo.addItem("1.7B（更准）", "1.7B")
        self.model_combo.addItem("0.6B（更快）", "0.6B")
        settings.addWidget(self.model_combo)
        settings.addSpacing(12)
        self.relative_check = QCheckBox("片段时间轴从 0 开始")
        self.relative_check.setToolTip("勾选后，输出 SRT 的 0 秒对应片段开始；不勾选则与源视频时间轴对齐")
        settings.addWidget(self.relative_check)
        layout.addLayout(settings)

        buttons = QHBoxLayout()
        self.add_btn = QPushButton("添加文件…")
        self.add_btn.clicked.connect(self._browse_files)
        self.start_btn = QPushButton("开始")
        self.start_btn.setMinimumHeight(38)
        self.start_btn.clicked.connect(self.start_next)
        self.cancel_btn = QPushButton("取消当前")
        self.cancel_btn.clicked.connect(self.cancel_current)
        self.remove_btn = QPushButton("移除选中")
        self.remove_btn.clicked.connect(self.remove_selected)
        self.copy_btn = QPushButton("复制 Prompt")
        self.copy_btn.setToolTip("复制选中文件的 summary-prompt.md 全文")
        self.copy_btn.clicked.connect(self.copy_prompt)
        self.open_btn = QPushButton("打开输出目录")
        self.open_btn.clicked.connect(self.open_output)
        buttons.addWidget(self.add_btn)
        buttons.addWidget(self.start_btn)
        buttons.addWidget(self.cancel_btn)
        buttons.addWidget(self.remove_btn)
        buttons.addStretch(1)
        buttons.addWidget(self.copy_btn)
        buttons.addWidget(self.open_btn)
        layout.addLayout(buttons)

        layout.addWidget(QLabel("字幕预览"))
        self.preview = QTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setFont(QFont("Microsoft YaHei UI", 10))
        self.preview.setPlaceholderText("完成后在这里预览 SRT")
        layout.addWidget(self.preview, 2)

        QShortcut(QKeySequence.Delete, self).activated.connect(self.remove_selected)

    def _load_config(self):
        data = {}
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
        self.output_edit.setText(data.get("output_dir", ""))
        model = data.get("model", "1.7B")
        idx = self.model_combo.findData(model)
        if idx >= 0:
            self.model_combo.setCurrentIndex(idx)
        self.relative_check.setChecked(bool(data.get("relative", False)))
        self.privacy_ack = bool(data.get("privacy_ack", False))

    def _save_config(self):
        try:
            CONFIG_PATH.write_text(json.dumps({
                "output_dir": self.output_edit.text().strip(),
                "model": self.model_combo.currentData(),
                "relative": self.relative_check.isChecked(),
                "privacy_ack": getattr(self, "privacy_ack", False),
            }, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _update_buttons(self):
        running = self.runner is not None
        self.start_btn.setEnabled(not running)
        self.cancel_btn.setEnabled(running)
        self.remove_btn.setEnabled(bool(self.table.selectionModel().selectedRows()))
        self.copy_btn.setEnabled(any(job.get("prompt") for job in self.queue))

    def _make_item(self, text, editable=False):
        item = QTableWidgetItem(text)
        flags = item.flags()
        if editable:
            item.setFlags(flags | Qt.ItemIsEditable)
        else:
            item.setFlags(flags & ~Qt.ItemIsEditable)
        return item

    def _append_row(self, job):
        row = self.table.rowCount()
        self.table.insertRow(row)
        name_item = self._make_item(Path(job["path"]).name)
        name_item.setToolTip(job["path"])
        self.table.setItem(row, 0, name_item)
        self.table.setItem(row, 1, self._make_item(job.get("duration_text", "")))
        start_item = self._make_item(job.get("start_text", "00:00:00"), editable=True)
        end_item = self._make_item(job.get("end_text", ""), editable=True)
        start_item.setToolTip("格式：时:分:秒，例如 00:10:00")
        end_item.setToolTip("格式：时:分:秒；留空表示到结尾")
        self.table.setItem(row, 2, start_item)
        self.table.setItem(row, 3, end_item)
        status = self._make_item(job.get("status", "等待"))
        self.table.setItem(row, 4, status)
        bar = QProgressBar()
        bar.setRange(0, 100)
        bar.setValue(job.get("progress", 0))
        self.table.setCellWidget(row, 5, bar)
        job.update({"row": row, "start_item": start_item, "end_item": end_item,
                    "status_item": status, "bar": bar})
        return row

    def _snapshot_times(self):
        for job in self.queue:
            if job.get("start_item") is not None:
                job["start_text"] = job["start_item"].text().strip() or "00:00:00"
            if job.get("end_item") is not None:
                job["end_text"] = job["end_item"].text().strip()

    def _rebuild_table(self):
        self._building = True
        self.table.setRowCount(0)
        for job in self.queue:
            self._append_row(job)
        self._building = False
        self._update_buttons()

    def add_files(self, paths):
        added = 0
        self._snapshot_times()
        existing = {q["path"] for q in self.queue}
        for p in paths:
            p = str(Path(p).resolve())
            if p in existing:
                continue
            duration = 0.0
            try:
                duration = float(probe(p).get("duration", 0) or 0)
            except Exception:
                pass
            job = {
                "path": p,
                "duration": duration,
                "duration_text": fmt_duration(duration) if duration else "",
                "start_text": "00:00:00",
                "end_text": fmt_time(duration) if duration else "",
                "status": "等待",
                "out": "",
                "progress": 0,
            }
            self.queue.append(job)
            self._append_row(job)
            existing.add(p)
            added += 1
        if added:
            self.statusBar().showMessage("已加入 %d 个文件" % added, 4000)

    def _pick(self):
        for job in self.queue:
            if job["status"] in ("等待", "失败", "已取消"):
                return job
        return None

    def _output_for(self, video, start=0.0):
        out_dir = self.output_edit.text().strip()
        p = Path(video)
        base = (Path(out_dir) / p.stem) if out_dir else p.with_suffix("")
        if start and start > 0:
            base = base.parent / (base.name + " " + fmt_time(start).replace(":", "-"))
        candidate = base.with_suffix(".srt")
        if not candidate.exists():
            return str(candidate)
        n = 1
        while True:
            alt = base.parent / ("%s (%d).srt" % (base.name, n))
            if not alt.exists():
                return str(alt)
            n += 1

    def start_next(self):
        if self.runner is not None:
            return
        if not models_ready(str(MODELS)):
            QMessageBox.warning(self, "缺少模型", "模型不完整，请先下载模型后再开始。")
            self.ask_download()
            return
        job = self._pick()
        if job is None:
            self.statusBar().showMessage("没有待处理的文件", 4000)
            return
        try:
            start = parse_time(job["start_item"].text()) or 0.0
            end_text = job["end_item"].text().strip()
            end = parse_time(end_text) if end_text else None
        except ValueError as exc:
            QMessageBox.warning(self, "时间格式错误", "%s\n\n格式：时:分:秒，例如 00:10:00" % exc)
            return
        duration = job.get("duration") or 0
        if duration and start >= duration:
            QMessageBox.warning(self, "开始时间无效", "开始时间必须小于视频时长 %s。" % job["duration_text"])
            return
        if end is None and duration:
            end = duration
        if duration and end is not None and end > duration:
            end = duration
        if end is not None and end <= start:
            QMessageBox.warning(self, "时间范围无效", "结束时间必须大于开始时间。")
            return
        if not job["out"]:
            job["out"] = self._output_for(job["path"], start)
        job["status"] = "运行中"
        job["progress"] = 0
        job["status_item"].setText("运行中")
        job["bar"].setValue(0)
        self.current_job = job
        self.runner = JobRunner(job["path"], job["out"], self.model_combo.currentData(),
                                start=start, end=end,
                                relative=self.relative_check.isChecked())
        self.runner.progress.connect(lambda obj, j=job: self._on_progress(j, obj))
        self.runner.done.connect(lambda obj, j=job: self._on_done(j, obj))
        self.runner.failed.connect(lambda msg, j=job: self._on_failed(j, msg))
        self.runner.start()
        self._save_config()
        self.statusBar().showMessage("正在处理：%s" % Path(job["path"]).name)
        self._update_buttons()

    def _on_progress(self, job, obj):
        total = obj.get("total") or 0
        done = obj.get("done") or 0
        pct = int(done * 100 / total) if total else 0
        job["progress"] = pct
        job["bar"].setValue(pct)
        stage = obj.get("stage")
        msg = obj.get("msg") or ""
        label = {"extract": "抽音轨", "vad": "切分语音", "load": "加载模型",
                 "asr": "识别", "align": "对齐", "cues": "生成字幕",
                 "warn": "警告"}.get(stage, stage)
        if stage in ("asr", "align"):
            job["status_item"].setText("%s %d%%" % (label, pct))
        else:
            job["status_item"].setText(label)
        self.statusBar().showMessage("%s · %s" % (Path(job["path"]).name, msg), 3000)

    def _on_done(self, job, obj):
        stats = obj.get("stats", {})
        job["status"] = "完成"
        job["status_item"].setText("完成")
        job["bar"].setValue(100)
        job["progress"] = 100
        job["prompt"] = stats.get("prompt")
        job["prompt_chars"] = stats.get("prompt_chars") or 0
        try:
            text = Path(job["out"]).read_text(encoding="utf-8-sig")
            self.preview.setPlainText(text)
        except Exception as exc:
            self.preview.setPlainText("读取字幕失败：%s" % exc)
        msg = "完成：%s 条字幕，用时 %s 秒" % (stats.get("cues", "?"), stats.get("total_s", "?"))
        if job.get("prompt"):
            msg += "；Prompt 已生成（%s 字）" % job.get("prompt_chars", 0)
        self.statusBar().showMessage(msg, 8000)

        if stats.get("prompt_over_limit"):
            QMessageBox.warning(self, "Prompt 可能超长",
                                "转写约 %s 字，可能超出部分模型的上下文窗口。\n"
                                "文件头已加警告；建议确认模型限制或分段处理。"
                                % stats.get("prompt_chars", 0))
        if job.get("prompt") and not getattr(self, "privacy_ack", False):
            QMessageBox.information(
                self, "隐私提示",
                "已生成 Prompt 文件，其中包含字幕全文。\n"
                "复制并发送给第三方 AI 时，内容会离开本机。")
            self.privacy_ack = True
            self._save_config()
        self.runner = None
        self.current_job = None
        self._update_buttons()
        self.start_next()

    def _on_failed(self, job, msg):
        job["status"] = "失败"
        job["status_item"].setText("失败")
        self.runner = None
        self.current_job = None
        self._update_buttons()
        QMessageBox.warning(self, "处理失败", "%s\n\n%s" % (Path(job["path"]).name, msg))
        self.statusBar().showMessage("失败：%s" % Path(job["path"]).name, 8000)

    def cancel_current(self):
        if self.runner is None:
            return
        job = self.current_job
        self.runner.cancel()
        self.runner = None
        self.current_job = None
        if job is not None:
            job["status"] = "已取消"
            job["status_item"].setText("已取消")
        self._update_buttons()
        self.statusBar().showMessage("已取消当前任务", 5000)

    def remove_selected(self):
        if self.table.state() == QTableWidget.EditingState:
            return
        rows = sorted({index.row() for index in self.table.selectionModel().selectedRows()},
                      reverse=True)
        if not rows:
            return
        jobs = [self.queue[r] for r in rows]
        running = [j for j in jobs if j["status"] == "运行中"]
        if running:
            ret = QMessageBox.question(self, "正在处理",
                                       "选中的文件正在处理，取消并移除吗？",
                                       QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if ret != QMessageBox.Yes:
                return
            if self.runner is not None:
                self.runner.cancel()
                self.runner = None
            self.current_job = None
        for job in jobs:
            if job in self.queue:
                self.queue.remove(job)
        self._rebuild_table()
        self.statusBar().showMessage("已移除 %d 个文件" % len(jobs), 3000)

    def _show_menu(self, pos):
        menu = QMenu(self)
        remove_action = menu.addAction("移除选中")
        remove_action.triggered.connect(self.remove_selected)
        requeue_action = menu.addAction("重新处理选中")
        requeue_action.triggered.connect(self.requeue_selected)
        open_prompt_action = menu.addAction("打开 Prompt 文件")
        open_prompt_action.triggered.connect(self.open_prompt)
        menu.exec(self.table.viewport().mapToGlobal(pos))

    def requeue_selected(self):
        rows = {index.row() for index in self.table.selectionModel().selectedRows()}
        for r in rows:
            job = self.queue[r]
            if job["status"] in ("完成", "失败", "已取消"):
                job["status"] = "等待"
                job["status_item"].setText("等待")
                job["progress"] = 0
                job["bar"].setValue(0)
                job["out"] = ""
        self._update_buttons()

    def _job_for_prompt(self):
        rows = [index.row() for index in self.table.selectionModel().selectedRows()]
        for row in rows:
            if 0 <= row < len(self.queue) and self.queue[row].get("prompt"):
                return self.queue[row]
        for job in reversed(self.queue):
            if job.get("prompt"):
                return job
        return None

    def copy_prompt(self):
        job = self._job_for_prompt()
        if job is None:
            self.statusBar().showMessage("还没有生成 Prompt", 3000)
            return
        try:
            text = Path(job["prompt"]).read_text(encoding="utf-8")
        except Exception as exc:
            QMessageBox.warning(self, "读取失败", str(exc))
            return
        QApplication.clipboard().setText(text)
        self.statusBar().showMessage("已复制 Prompt：%d 字" % len(text), 5000)

    def open_prompt(self):
        job = self._job_for_prompt()
        if job and Path(job["prompt"]).exists():
            os.startfile(str(job["prompt"]))
        else:
            self.statusBar().showMessage("还没有生成 Prompt", 3000)

    def _browse_files(self):
        patterns = " ".join("*" + ext for ext in sorted(MEDIA_EXTS))
        files, _ = QFileDialog.getOpenFileNames(
            self, "选择音视频文件", str(ROOT),
            "音视频文件 (%s);;所有文件 (*.*)" % patterns)
        if files:
            self.add_files(files)

    def _browse_output(self):
        d = QFileDialog.getExistingDirectory(self, "选择输出目录", self.output_edit.text() or str(ROOT))
        if d:
            self.output_edit.setText(d)

    def open_output(self):
        target = None
        for job in reversed(self.queue):
            if job["out"]:
                target = Path(job["out"]).parent
                break
        if target and target.exists():
            os.startfile(str(target))
        else:
            self.statusBar().showMessage("还没有输出目录", 3000)

    def ask_download(self):
        if self.download_thread is not None:
            return
        ret = QMessageBox.question(
            self, "下载模型",
            "需要从 ModelScope 下载约 8.4 GB 模型（首次启动）。\n现在下载吗？",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
        if ret != QMessageBox.Yes:
            return
        dlg = QProgressDialog("准备下载…", "取消", 0, 100, self)
        dlg.setWindowTitle("下载模型")
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(0)
        dlg.setAutoClose(False)
        dlg.setAutoReset(False)
        thread = ModelDownloadThread(self)
        self.download_thread = thread

        def on_progress(model, done, total):
            name = model.split("/")[-1]
            pct = int(done * 100 / total) if total else 0
            dlg.setLabelText("正在下载 %s\n%d%%" % (name, pct))
            dlg.setValue(pct)

        def on_ok():
            dlg.close()
            thread.wait(3000)
            self.download_thread = None
            self.start_btn.setEnabled(True)
            self.statusBar().showMessage("模型下载完成", 5000)

        def on_fail(msg):
            dlg.close()
            thread.wait(3000)
            self.download_thread = None
            self.start_btn.setEnabled(True)
            QMessageBox.critical(self, "下载失败", msg)

        thread.progress.connect(on_progress)
        thread.ok.connect(on_ok)
        thread.fail.connect(on_fail)
        self.start_btn.setEnabled(False)
        thread.start()

    def closeEvent(self, event):
        self._save_config()
        if self.runner is not None:
            self.runner.kill()
        if self.download_thread is not None:
            self.download_thread.terminate()
        event.accept()
