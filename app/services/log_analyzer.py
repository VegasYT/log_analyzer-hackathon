import re
import math
from datetime import datetime
from typing import List, Dict, Any, Tuple
import pandas as pd
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from app.schemas.analyze import LogAnalysisResult


class LogAnalyzer:
    """Сервис для анализа лог-файлов и обнаружения проблем/аномалий"""

    # Веса скоринга (из predict.py)
    W_WARN_PROB = 0.45
    W_ERR_PROB = 0.35
    W_COMP = 0.10
    W_TIME = 0.10

    # TF-IDF пороги (из predict.py)
    TOPK_ANOM = 3
    ANOM_SIM_THRESH = 0.25      # min similarity для принятия TF-IDF кандидата аномалии
    TFIDF_PROB_THRESH = 0.12   # min similarity для warn->problem fallback

    def __init__(self, classification_data: List[dict]):
        """
        Инициализация анализатора с данными классификации из CSV

        Args:
            classification_data: Список правил классификации из CSV
        """
        self.classification_data = classification_data
        self._raw_results = []  # Храним сырые результаты для XLSX
        self._prepare_tfidf()

    def _prepare_tfidf(self):
        """Подготовка TF-IDF векторизаторов из CSV данных"""
        df = pd.DataFrame(self.classification_data)

        # Определяем колонки автоматически
        cols = [c.strip() for c in df.columns]
        col_map = {}

        for c in cols:
            lc = c.lower()
            if "id" in lc and "аномал" in lc:
                col_map['id_anomaly'] = c
            elif "аномал" in lc and 'id' not in lc:
                col_map['anomaly_text'] = c
            elif "id" in lc and "проблем" in lc:
                col_map['id_problem'] = c
            elif "проблем" in lc and 'id' not in lc:
                col_map['problem_text'] = c

        # Нормализация текстов
        if 'anomaly_text' in col_map:
            df[col_map['anomaly_text']] = df[col_map['anomaly_text']].astype(str).str.lower().str.strip()
        if 'problem_text' in col_map:
            df[col_map['problem_text']] = df[col_map['problem_text']].astype(str).str.lower().str.strip()
        if 'id_anomaly' in col_map:
            df[col_map['id_anomaly']] = df[col_map['id_anomaly']].astype(str)
        if 'id_problem' in col_map:
            df[col_map['id_problem']] = df[col_map['id_problem']].astype(str)

        # Структуры данных
        self.anomaly_to_problems = {}
        self.problem_texts_map = {}

        for _, r in df.iterrows():
            atext = r.get(col_map.get('anomaly_text', ''), '')
            aid = r.get(col_map.get('id_anomaly', ''), 'Unknown')
            pid = r.get(col_map.get('id_problem', ''), 'Unknown')
            ptext = r.get(col_map.get('problem_text', ''), '')

            self.anomaly_to_problems.setdefault(atext, []).append({
                "anomaly_id": aid,
                "problem_id": pid,
                "problem_text": ptext
            })

            if pid not in self.problem_texts_map:
                self.problem_texts_map[pid] = ptext

        # Создаем TF-IDF векторизаторы с обработкой ошибок
        self.problem_ids = list(self.problem_texts_map.keys())
        problem_texts = [self.problem_texts_map[pid] for pid in self.problem_ids]

        if problem_texts:
            try:
                # Используем дефолтные параметры как в predict.py
                self.vectorizer_prob = TfidfVectorizer().fit(problem_texts)
                self.prob_vectors = self.vectorizer_prob.transform(problem_texts)
            except ValueError as e:
                print(f"Ошибка при создании векторизатора для проблем: {e}")
                self.vectorizer_prob = None
                self.prob_vectors = None
        else:
            self.vectorizer_prob = None
            self.prob_vectors = None

        all_anom_texts = list(self.anomaly_to_problems.keys())
        if all_anom_texts:
            try:
                # Используем дефолтные параметры как в predict.py
                self.vectorizer_anom = TfidfVectorizer().fit(all_anom_texts)
                self.anom_vectors = self.vectorizer_anom.transform(all_anom_texts)
                self.all_anom_texts = all_anom_texts
            except ValueError as e:
                print(f"Ошибка при создании векторизатора для аномалий: {e}")
                self.vectorizer_anom = None
                self.anom_vectors = None
                self.all_anom_texts = []
        else:
            self.vectorizer_anom = None
            self.anom_vectors = None
            self.all_anom_texts = []

        self.pid_to_idx = {pid: idx for idx, pid in enumerate(self.problem_ids)}

    def _parse_log_line(self, line: str) -> Dict[str, Any]:
        """Парсинг строки лога"""
        ts_re = re.compile(
            r'(?P<ts>\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})\s+'
            r'(?P<level>INFO|ERROR|WARNING)\s+'
            r'(?P<component>[^:]+):\s*(?P<msg>.*)'
        )

        m = ts_re.match(line)
        if not m:
            return {
                "ts": None,
                "level": None,
                "component": None,
                "message": None,
                "full": line.strip()
            }

        ts = m.group("ts")
        try:
            ts_dt = datetime.fromisoformat(ts)
        except:
            ts_dt = None

        return {
            "ts": ts_dt,
            "level": m.group("level"),
            "component": m.group("component").strip().lower(),
            "message": m.group("msg").strip().lower(),
            "full": line.strip()
        }

    def _time_score(self, t1, t2):
        """Вычисление временного скора между двумя timestamp"""
        if t1 is None or t2 is None:
            return 0.0
        diff = abs((t1 - t2).total_seconds())
        return math.exp(-diff / 3600.0)

    async def analyze_all_logs(
        self,
        log_files_data: List[Tuple[str, List[str]]]
    ) -> List[Dict[str, Any]]:
        """
        Анализ всех лог-файлов вместе (как в predict.py)

        Args:
            log_files_data: Список кортежей (file_name, log_lines)

        Returns:
            Список результатов анализа для XLSX
        """
        # Парсим все логи из всех файлов
        all_logs = []
        for file_name, log_lines in log_files_data:
            for i, line in enumerate(log_lines, start=1):
                parsed = self._parse_log_line(line)
                parsed['line_num'] = i
                parsed['file'] = file_name
                all_logs.append(parsed)

        # Фильтруем ERROR и WARNING
        error_logs = [L for L in all_logs if L.get("level") == "ERROR"]
        warning_logs = [L for L in all_logs if L.get("level") == "WARNING"]

        # Предвычисляем векторы для ERROR
        err_msgs = [e["message"] or "" for e in error_logs]
        err_prob_vecs = None
        if err_msgs and self.vectorizer_prob:
            err_prob_vecs = self.vectorizer_prob.transform(err_msgs)

        results = []
        pid_to_idx = {pid: idx for idx, pid in enumerate(self.problem_ids)}

        # Обрабатываем каждый WARNING (строгая логика из predict.py)
        for warn in warning_logs:
            warn_msg = (warn.get("message") or "").lower()
            warn_comp = (warn.get("component") or "").lower()
            warn_ts = warn.get("ts")

            # 1) Приоритет: прямые подстрочные совпадения anomaly_text in warn_msg
            candidate_rows = []
            for atext, rows in self.anomaly_to_problems.items():
                if atext and atext in warn_msg:
                    candidate_rows.extend(rows)
            direct_hit = len(candidate_rows) > 0

            # 2) Если прямых совпадений нет — TF-IDF по anomaly_texts
            if not direct_hit and self.vectorizer_anom is not None:
                warn_vec_an = self.vectorizer_anom.transform([warn_msg])
                sims = cosine_similarity(warn_vec_an, self.anom_vectors)[0]
                top_idx = np.argsort(sims)[-self.TOPK_ANOM:][::-1]
                for idx in top_idx:
                    if sims[idx] >= self.ANOM_SIM_THRESH:
                        a_text = self.all_anom_texts[idx]
                        candidate_rows.extend(self.anomaly_to_problems.get(a_text, []))

            # 3) Fallback warn->problem
            if not candidate_rows and self.vectorizer_prob:
                warn_vec_prob = self.vectorizer_prob.transform([warn_msg])
                sims = cosine_similarity(warn_vec_prob, self.prob_vectors)[0]
                best_idx = int(np.argmax(sims))
                if sims[best_idx] >= self.TFIDF_PROB_THRESH:
                    topk = np.argsort(sims)[-self.TOPK_ANOM:][::-1]
                    for idx in topk:
                        if sims[idx] >= self.TFIDF_PROB_THRESH:
                            pid = self.problem_ids[idx]
                            candidate_rows.append({
                                "anomaly_id": "Unknown",
                                "problem_id": pid,
                                "problem_text": self.problem_texts_map[pid]
                            })

            # Если нет кандидатов — отметим Unknown
            if not candidate_rows:
                results.append({
                    "anomaly_id": "Unknown",
                    "problem_id": "Unknown",
                    "line_number": warn['line_num'],
                    "line_content": warn.get("full"),
                    "file_name": warn['file']
                })
                continue

            # Уникализируем кандидатов
            uniq = {}
            for c in candidate_rows:
                key = (c.get("anomaly_id", "Unknown"), c["problem_id"])
                if key not in uniq:
                    uniq[key] = c
            candidate_rows = list(uniq.values())

            # Подготовка warn->problem vector
            if self.vectorizer_prob:
                warn_vec_prob = self.vectorizer_prob.transform([warn_msg])
            else:
                warn_vec_prob = None

            # Скоринг кандидатов
            best = {"score": -1.0, "anomaly_id": None, "problem_id": None, "error_log": None}

            for crow in candidate_rows:
                pid = crow["problem_id"]
                ptext = crow["problem_text"]
                aid = crow.get("anomaly_id", "Unknown")
                pid_idx = pid_to_idx.get(pid, None)

                # Strong match: ERROR содержащий problem_text
                strong_matches = [
                    (i, e) for i, e in enumerate(error_logs)
                    if ptext and ptext in (e.get("message") or "")
                ]

                if strong_matches:
                    for e_idx, err in strong_matches:
                        sim_warn_prob = float(cosine_similarity(warn_vec_prob, self.prob_vectors[pid_idx])[0][0]) if warn_vec_prob is not None and pid_idx is not None else 0.0
                        sim_err_prob = float(cosine_similarity(err_prob_vecs[e_idx], self.prob_vectors[pid_idx])[0][0]) if err_prob_vecs is not None and pid_idx is not None else 0.0
                        comp_match = 1.0 if (warn_comp and err.get("component") and warn_comp == err["component"]) else 0.0
                        ts_sim = self._time_score(warn_ts, err["ts"])
                        score = (self.W_WARN_PROB * sim_warn_prob + self.W_ERR_PROB * sim_err_prob +
                                self.W_COMP * comp_match + self.W_TIME * ts_sim) + 1.0
                        if score > best["score"]:
                            best.update({"score": score, "anomaly_id": aid, "problem_id": pid, "error_log": err})
                else:
                    # Нет strong match — проверяем все ERROR
                    if error_logs:
                        for e_idx, err in enumerate(error_logs):
                            sim_warn_prob = float(cosine_similarity(warn_vec_prob, self.prob_vectors[pid_idx])[0][0]) if warn_vec_prob is not None and pid_idx is not None else 0.0
                            sim_err_prob = float(cosine_similarity(err_prob_vecs[e_idx], self.prob_vectors[pid_idx])[0][0]) if err_prob_vecs is not None and pid_idx is not None else 0.0
                            comp_match = 1.0 if (warn_comp and err.get("component") and warn_comp == err["component"]) else 0.0
                            ts_sim = self._time_score(warn_ts, err["ts"])
                            score = (self.W_WARN_PROB * sim_warn_prob + self.W_ERR_PROB * sim_err_prob +
                                    self.W_COMP * comp_match + self.W_TIME * ts_sim)
                            if ptext and ptext in (err.get("message") or ""):
                                score += 0.5
                            if score > best["score"]:
                                best.update({"score": score, "anomaly_id": aid, "problem_id": pid, "error_log": err})
                    else:
                        # Нет ERROR — оцениваем только warn<->problem
                        sim_warn_prob = float(cosine_similarity(warn_vec_prob, self.prob_vectors[pid_idx])[0][0]) if warn_vec_prob is not None and pid_idx is not None else 0.0
                        if sim_warn_prob > best["score"]:
                            best.update({"score": sim_warn_prob, "anomaly_id": aid, "problem_id": pid, "error_log": None})

            # Формируем результат (как в predict.py)
            chosen_anom = best["anomaly_id"] or "Unknown"
            chosen_pid = best["problem_id"] or "Unknown"
            err = best.get("error_log")

            if err:
                result_item = {
                    "anomaly_id": chosen_anom,
                    "problem_id": chosen_pid,
                    "line_number": err['line_num'],
                    "line_content": err['full'],
                    "file_name": err['file']
                }
            else:
                result_item = {
                    "anomaly_id": chosen_anom,
                    "problem_id": chosen_pid,
                    "line_number": warn['line_num'],
                    "line_content": warn.get("full"),
                    "file_name": warn['file']
                }

            results.append(result_item)

        # Сохраняем сырые результаты для XLSX
        self._raw_results = results
        return results

    async def analyze_log_file(
        self,
        file_name: str,
        log_lines: List[str]
    ) -> LogAnalysisResult:
        """
        Анализ одного лог-файла и возврат результатов

        Args:
            file_name: Имя лог-файла
            log_lines: Список строк лога

        Returns:
            LogAnalysisResult с обнаруженными проблемами и аномалиями
        """
        # Парсим все логи
        logs = []
        for i, line in enumerate(log_lines, start=1):
            parsed = self._parse_log_line(line)
            parsed['line_num'] = i
            logs.append(parsed)

        # Фильтруем ERROR и WARNING
        error_logs = [L for L in logs if L.get("level") == "ERROR"]
        warning_logs = [L for L in logs if L.get("level") == "WARNING"]

        # Предвычисляем векторы для ERROR
        err_msgs = [e["message"] or "" for e in error_logs]
        err_prob_vecs = None
        if err_msgs and self.vectorizer_prob:
            err_prob_vecs = self.vectorizer_prob.transform(err_msgs)

        results = []

        # Обрабатываем каждый WARNING (строгая логика из predict.py)
        for warn in warning_logs:
            warn_msg = (warn.get("message") or "").lower()
            warn_comp = (warn.get("component") or "").lower()
            warn_ts = warn.get("ts")

            # 1) Приоритет: прямые подстрочные совпадения anomaly_text in warn_msg
            candidate_rows = []
            for atext, rows in self.anomaly_to_problems.items():
                if atext and atext in warn_msg:
                    candidate_rows.extend(rows)
            direct_hit = len(candidate_rows) > 0

            # 2) Если прямых совпадений нет — TF-IDF по anomaly_texts, но только если similarity >= ANOM_SIM_THRESH
            if not direct_hit and self.vectorizer_anom is not None:
                warn_vec_an = self.vectorizer_anom.transform([warn_msg])
                sims = cosine_similarity(warn_vec_an, self.anom_vectors)[0]
                top_idx = np.argsort(sims)[-self.TOPK_ANOM:][::-1]
                for idx in top_idx:
                    if sims[idx] >= self.ANOM_SIM_THRESH:
                        a_text = self.all_anom_texts[idx]
                        candidate_rows.extend(self.anomaly_to_problems.get(a_text, []))

            # 3) Если всё ещё нет кандидатов — fallback warn->problem (TF-IDF), но только если similarity >= TFIDF_PROB_THRESH
            if not candidate_rows and self.vectorizer_prob:
                warn_vec_prob = self.vectorizer_prob.transform([warn_msg])
                sims = cosine_similarity(warn_vec_prob, self.prob_vectors)[0]
                best_idx = int(np.argmax(sims))
                if sims[best_idx] >= self.TFIDF_PROB_THRESH:
                    # добавляем top K problems как кандидатов (anomaly_id unknown)
                    topk = np.argsort(sims)[-self.TOPK_ANOM:][::-1]
                    for idx in topk:
                        if sims[idx] >= self.TFIDF_PROB_THRESH:
                            pid = self.problem_ids[idx]
                            candidate_rows.append({
                                "anomaly_id": "Unknown",
                                "problem_id": pid,
                                "problem_text": self.problem_texts_map[pid]
                            })

            # Если нет кандидатов — отметим Unknown
            if not candidate_rows:
                results.append({
                    "anomaly_id": "Unknown",
                    "problem_id": "Unknown",
                    "line_number": warn['line_num'],
                    "line_content": warn.get("full"),
                    "severity": "unknown"
                })
                continue

            # Уникализируем кандидатов
            uniq = {}
            for c in candidate_rows:
                key = (c.get("anomaly_id", "Unknown"), c["problem_id"])
                if key not in uniq:
                    uniq[key] = c
            candidate_rows = list(uniq.values())

            # Подготовка warn->problem vector
            if self.vectorizer_prob:
                warn_vec_prob = self.vectorizer_prob.transform([warn_msg])
            else:
                warn_vec_prob = None

            # Скоринг кандидатов
            best = {"score": -1.0, "anomaly_id": None, "problem_id": None, "error_log": None}

            for crow in candidate_rows:
                pid = crow["problem_id"]
                ptext = crow["problem_text"]
                aid = crow.get("anomaly_id", "Unknown")
                pid_idx = self.pid_to_idx.get(pid, None)

                # Сначала попробуем найти ERROR-строки, содержащие problem_text (strong match)
                strong_matches = [
                    (i, e) for i, e in enumerate(error_logs)
                    if ptext and ptext in (e.get("message") or "")
                ]

                # Если есть strong_matches — это приоритетные кандидаты
                if strong_matches:
                    for e_idx, err in strong_matches:
                        sim_warn_prob = float(cosine_similarity(warn_vec_prob, self.prob_vectors[pid_idx])[0][0]) if warn_vec_prob is not None and pid_idx is not None else 0.0
                        sim_err_prob = float(cosine_similarity(err_prob_vecs[e_idx], self.prob_vectors[pid_idx])[0][0]) if err_prob_vecs is not None and pid_idx is not None else 0.0
                        comp_match = 1.0 if (warn_comp and err.get("component") and warn_comp == err["component"]) else 0.0
                        ts_sim = self._time_score(warn_ts, err["ts"])
                        score = (self.W_WARN_PROB * sim_warn_prob + self.W_ERR_PROB * sim_err_prob +
                                self.W_COMP * comp_match + self.W_TIME * ts_sim) + 1.0
                        if score > best["score"]:
                            best.update({"score": score, "anomaly_id": aid, "problem_id": pid, "error_log": err})
                else:
                    # Нет strong match — проверяем все ERROR и выбираем лучший по score
                    if error_logs:
                        for e_idx, err in enumerate(error_logs):
                            sim_warn_prob = float(cosine_similarity(warn_vec_prob, self.prob_vectors[pid_idx])[0][0]) if warn_vec_prob is not None and pid_idx is not None else 0.0
                            sim_err_prob = float(cosine_similarity(err_prob_vecs[e_idx], self.prob_vectors[pid_idx])[0][0]) if err_prob_vecs is not None and pid_idx is not None else 0.0
                            comp_match = 1.0 if (warn_comp and err.get("component") and warn_comp == err["component"]) else 0.0
                            ts_sim = self._time_score(warn_ts, err["ts"])
                            score = (self.W_WARN_PROB * sim_warn_prob + self.W_ERR_PROB * sim_err_prob +
                                    self.W_COMP * comp_match + self.W_TIME * ts_sim)
                            # Небольшой бонус, если problem_text частично в err
                            if ptext and ptext in (err.get("message") or ""):
                                score += 0.5
                            if score > best["score"]:
                                best.update({"score": score, "anomaly_id": aid, "problem_id": pid, "error_log": err})
                    else:
                        # Нет ERROR в кейсе — оцениваем только warn<->problem
                        sim_warn_prob = float(cosine_similarity(warn_vec_prob, self.prob_vectors[pid_idx])[0][0]) if warn_vec_prob is not None and pid_idx is not None else 0.0
                        if sim_warn_prob > best["score"]:
                            best.update({"score": sim_warn_prob, "anomaly_id": aid, "problem_id": pid, "error_log": None})

            # Формируем результат
            chosen_anom = best["anomaly_id"] or "Unknown"
            chosen_pid = best["problem_id"] or "Unknown"
            err = best.get("error_log")

            result_item = {
                "anomaly_id": chosen_anom,
                "problem_id": chosen_pid,
                "line_number": err['line_num'] if err else warn['line_num'],
                "line_content": err['full'] if err else warn.get("full"),
                "severity": "high" if err else "medium",
                "file_name": file_name
            }
            results.append(result_item)
            # Сохраняем сырые результаты для XLSX
            self._raw_results.append(result_item)

        # Формируем problems и anomalies
        problems = []
        anomalies = []

        for r in results:
            if r['problem_id'] != "Unknown":
                problems.append({
                    "problem_id": r['problem_id'],
                    "line_number": r['line_number'],
                    "line_content": r['line_content'],
                    "severity": r['severity']
                })

            if r['anomaly_id'] != "Unknown":
                anomalies.append({
                    "anomaly_id": r['anomaly_id'],
                    "line_number": r['line_number'],
                    "line_content": r['line_content']
                })

        return LogAnalysisResult(
            file_name=file_name,
            total_lines=len(log_lines),
            problems_found=problems,
            anomalies_found=anomalies,
            summary=f"Обнаружено {len(problems)} проблем и {len(anomalies)} аномалий из {len(warning_logs)} предупреждений"
        )

    def generate_xlsx_report(self, results: List[Dict[str, Any]], output_path: str, case_id: int = 1) -> str:
        """
        Генерирует XLSX отчет в формате predict.py

        Args:
            results: Список результатов анализа (из analyze_log_file)
            output_path: Путь для сохранения XLSX файла
            case_id: ID кейса (по умолчанию 1)

        Returns:
            Путь к созданному XLSX файлу
        """
        # Формируем данные в формате predict.py
        xlsx_data = []
        for r in results:
            xlsx_data.append({
                "Case_ID": case_id,
                "Anomaly_ID": r.get("anomaly_id", "Unknown"),
                "Problem_ID": r.get("problem_id", "Unknown"),
                "Log_File": r.get("file_name", "Unknown"),
                "Line_Num": r.get("line_number", -1),
                "Log_Text": r.get("line_content", "")
            })

        # Создаем DataFrame и удаляем дубликаты
        df_out = pd.DataFrame(xlsx_data, columns=["Case_ID", "Anomaly_ID", "Problem_ID", "Log_File", "Line_Num", "Log_Text"])
        df_out = df_out.drop_duplicates(subset=["Case_ID", "Anomaly_ID", "Problem_ID", "Log_File", "Line_Num"])

        # Сохраняем в XLSX
        df_out.to_excel(output_path, index=False)

        return output_path
