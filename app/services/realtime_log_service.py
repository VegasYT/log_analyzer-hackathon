import os
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
from sqlalchemy.orm import Session
from sklearn.metrics.pairwise import cosine_similarity
import numpy as np
from app.db.models import LogFilePosition, LogWarning, MonitoredError
from app.services.log_analyzer import LogAnalyzer

# Константы для мониторинга ERROR
LOW_CONFIDENCE_THRESHOLD = 0.3
MIN_CONFIDENCE_IMPROVEMENT = 0.10
MONITORING_WINDOW_HOURS = 4


class RealtimeLogService:
    """Сервис для анализа логов в режиме реального времени"""

    @staticmethod
    async def get_or_create_position(db: Session, file_name: str) -> LogFilePosition:
        """
        Получить или создать запись позиции для файла

        Args:
            db: SQLAlchemy сессия
            file_name: Имя файла

        Returns:
            LogFilePosition объект
        """
        pos = db.query(LogFilePosition).filter(
            LogFilePosition.file_name == file_name
        ).first()

        if not pos:
            pos = LogFilePosition(
                file_name=file_name,
                last_position=0,
                last_line_number=0
            )
            db.add(pos)
            db.commit()
            db.refresh(pos)

        return pos

    @staticmethod
    async def update_position(
        db: Session,
        file_name: str,
        position: int,
        line_num: int,
        last_log_timestamp: Optional[datetime] = None
    ) -> None:
        """
        Обновить позицию после анализа

        Args:
            db: SQLAlchemy сессия
            file_name: Имя файла
            position: Новая позиция в байтах
            line_num: Номер последней обработанной строки
            last_log_timestamp: Timestamp последнего обработанного лога (опционально)
        """
        pos = await RealtimeLogService.get_or_create_position(db, file_name)
        pos.last_position = position
        pos.last_line_number = line_num
        pos.last_analyzed_at = datetime.utcnow()

        # Обновляем timestamp последнего лога если он передан
        if last_log_timestamp is not None:
            pos.last_log_timestamp = last_log_timestamp

        db.commit()

    @staticmethod
    async def save_warning_log(db: Session, file_name: str, parsed_log: Dict[str, Any]) -> None:
        """
        Сохранить WARNING лог в БД

        Args:
            db: SQLAlchemy сессия
            file_name: Имя файла
            parsed_log: Распарсенный лог
        """
        warning = LogWarning(
            file_name=file_name,
            timestamp=parsed_log.get('ts'),
            level=parsed_log.get('level', 'WARNING'),
            component=parsed_log.get('component'),
            message=parsed_log.get('message'),
            line_number=parsed_log.get('line_num', 0),
            line_content=parsed_log.get('full', '')
        )
        db.add(warning)
        db.commit()

    @staticmethod
    async def get_recent_warnings(
        db: Session,
        file_name: str,
        hours: int = 4
    ) -> List[LogWarning]:
        """
        Получить WARNING за последние N часов (от текущего времени)

        Args:
            db: SQLAlchemy сессия
            file_name: Имя файла
            hours: Количество часов

        Returns:
            Список LogWarning объектов
        """
        cutoff_time = datetime.utcnow() - timedelta(hours=hours)

        return db.query(LogWarning).filter(
            LogWarning.file_name == file_name,
            LogWarning.timestamp >= cutoff_time
        ).order_by(LogWarning.timestamp.desc()).all()

    @staticmethod
    async def get_recent_warnings_by_time(
        db: Session,
        file_name: str,
        cutoff_time: datetime
    ) -> List[LogWarning]:
        """
        Получить WARNING начиная с определённого времени (только для одного файла)

        Args:
            db: SQLAlchemy сессия
            file_name: Имя файла
            cutoff_time: Время отсечки (WARNING с timestamp >= cutoff_time)

        Returns:
            Список LogWarning объектов
        """
        return db.query(LogWarning).filter(
            LogWarning.file_name == file_name,
            LogWarning.timestamp >= cutoff_time
        ).order_by(LogWarning.timestamp.desc()).all()

    @staticmethod
    async def get_all_recent_warnings_by_time(
        db: Session,
        cutoff_time: datetime
    ) -> List[LogWarning]:
        """
        Получить WARNING из ВСЕХ файлов начиная с определённого времени

        Args:
            db: SQLAlchemy сессия
            cutoff_time: Время отсечки (WARNING с timestamp >= cutoff_time)

        Returns:
            Список LogWarning объектов из всех файлов
        """
        return db.query(LogWarning).filter(
            LogWarning.timestamp >= cutoff_time
        ).order_by(LogWarning.timestamp.desc()).all()

    @staticmethod
    async def cleanup_old_warnings(db: Session, hours: int = 4) -> int:
        """
        Очистка старых WARNING (запускать периодически)

        Отсчитывает время от самого нового лога ЛЮБОГО УРОВНЯ (INFO, WARNING, ERROR и т.д.)
        из всех отслеживаемых файлов, сохраненного в LogFilePosition.last_log_timestamp.
        Это позволяет корректно удалять старые WARNING даже если логи не обновлялись какое-то время.

        Args:
            db: SQLAlchemy сессия
            hours: Удалить WARNING старше N часов от самого нового лога

        Returns:
            Количество удаленных записей
        """
        # Находим самый новый timestamp среди всех отслеживаемых файлов
        newest_position = db.query(LogFilePosition).filter(
            LogFilePosition.last_log_timestamp.isnot(None)
        ).order_by(
            LogFilePosition.last_log_timestamp.desc()
        ).first()

        # Если нет ни одного файла с timestamp, ничего не удаляем
        if not newest_position or not newest_position.last_log_timestamp:
            return 0

        # Вычисляем cutoff_time от времени самого нового лога (из любого файла)
        cutoff_time = newest_position.last_log_timestamp - timedelta(hours=hours)

        deleted_count = db.query(LogWarning).filter(
            LogWarning.timestamp < cutoff_time
        ).delete()

        db.commit()
        return deleted_count

    @staticmethod
    async def save_or_update_monitored_error(
        db: Session,
        file_name: str,
        error_log: Dict[str, Any],
        analysis: Dict[str, Any]
    ) -> tuple[MonitoredError, bool]:
        """
        Сохранить или обновить мониторируемый ERROR

        Args:
            db: SQLAlchemy сессия
            file_name: Имя файла
            error_log: ERROR лог
            analysis: Результат анализа

        Returns:
            Tuple (MonitoredError объект, is_update: bool)
        """
        error_timestamp = error_log.get('ts')
        if not error_timestamp:
            return None, False

        # Генерируем ID
        error_id = MonitoredError.generate_error_id(
            file_name,
            error_log.get('line_num', 0),
            error_timestamp
        )

        # Проверяем существует ли уже
        monitored = db.query(MonitoredError).filter(
            MonitoredError.error_id == error_id
        ).first()

        confidence = analysis.get('score', 0.0)

        if monitored:
            # Обновляем если уверенность улучшилась
            improvement = confidence - monitored.best_confidence
            if improvement >= MIN_CONFIDENCE_IMPROVEMENT:
                monitored.best_confidence = confidence
                monitored.best_anomaly_id = analysis.get('anomaly_id')
                monitored.best_problem_id = analysis.get('problem_id')
                monitored.best_warning_file_name = analysis.get('warning_file_name')
                monitored.best_warning_line_number = analysis.get('warning_line_number')
                monitored.best_warning_line_content = analysis.get('warning_line_content')
                monitored.best_severity = analysis.get('severity', 'high')
                monitored.last_updated_at = datetime.utcnow()
                monitored.updates_count += 1

                db.commit()
                db.refresh(monitored)
                return monitored, True  # Это обновление
            else:
                return monitored, False  # Недостаточное улучшение

        else:
            # Создаём новую запись
            # expires_at = error_timestamp + 4 часа
            expires_at = error_timestamp + timedelta(hours=MONITORING_WINDOW_HOURS)

            monitored = MonitoredError(
                error_id=error_id,
                file_name=file_name,
                error_timestamp=error_timestamp,
                error_line_number=error_log.get('line_num', 0),
                error_line_content=error_log.get('full', ''),
                best_confidence=confidence,
                best_anomaly_id=analysis.get('anomaly_id'),
                best_problem_id=analysis.get('problem_id'),
                best_warning_file_name=analysis.get('warning_file_name'),
                best_warning_line_number=analysis.get('warning_line_number'),
                best_warning_line_content=analysis.get('warning_line_content'),
                best_severity=analysis.get('severity', 'high'),
                first_analyzed_at=datetime.utcnow(),
                last_updated_at=datetime.utcnow(),
                updates_count=0,
                status='monitoring',
                expires_at=expires_at
            )

            db.add(monitored)
            db.commit()
            db.refresh(monitored)
            return monitored, False  # Это первичная запись

    @staticmethod
    async def get_active_monitored_errors(db: Session) -> List[MonitoredError]:
        """
        Получить все активные мониторируемые ERROR

        Args:
            db: SQLAlchemy сессия

        Returns:
            Список MonitoredError объектов
        """
        # Находим самый новый timestamp среди всех отслеживаемых файлов
        newest_position = db.query(LogFilePosition).filter(
            LogFilePosition.last_log_timestamp.isnot(None)
        ).order_by(
            LogFilePosition.last_log_timestamp.desc()
        ).first()

        # Если нет ни одного файла с timestamp, используем текущее время
        if not newest_position or not newest_position.last_log_timestamp:
            now = datetime.utcnow()
        else:
            now = newest_position.last_log_timestamp

        return db.query(MonitoredError).filter(
            MonitoredError.status == 'monitoring',
            MonitoredError.expires_at > now
        ).all()

    @staticmethod
    async def reanalyze_monitored_error_with_new_warning(
        db: Session,
        monitored_error: MonitoredError,
        new_warning: LogWarning,
        analyzer: LogAnalyzer
    ) -> Optional[Dict[str, Any]]:
        """
        Переанализировать мониторируемый ERROR с учётом нового WARNING

        Args:
            db: SQLAlchemy сессия
            monitored_error: MonitoredError объект
            new_warning: Новый LogWarning
            analyzer: LogAnalyzer экземпляр

        Returns:
            Dict с результатами если confidence улучшился, иначе None
        """
        # Формируем ERROR лог для анализа
        error_log = {
            "ts": monitored_error.error_timestamp,
            "level": "ERROR",
            "line_num": monitored_error.error_line_number,
            "full": monitored_error.error_line_content,
            "message": monitored_error.error_line_content,
            "component": None
        }

        # Получаем все WARNING в окне времени
        cutoff_time = monitored_error.error_timestamp - timedelta(hours=4)
        end_time = datetime.utcnow()  # До текущего момента (включая новые)

        recent_warnings = db.query(LogWarning).filter(
            LogWarning.timestamp >= cutoff_time,
            LogWarning.timestamp <= end_time
        ).order_by(LogWarning.timestamp.desc()).all()

        if not recent_warnings:
            return None

        # Конвертируем в формат для анализа
        warning_logs = []
        for w in recent_warnings:
            warning_logs.append({
                "ts": w.timestamp,
                "level": w.level,
                "component": w.component,
                "message": w.message,
                "line_num": w.line_number,
                "full": w.line_content,
                "file_name": w.file_name
            })

        # Анализируем
        from app.services.realtime_log_service import RealtimeLogService
        result = await RealtimeLogService._analyze_error_with_warnings(
            error_log=error_log,
            warning_logs=warning_logs,
            analyzer=analyzer
        )

        new_confidence = result.get('score', 0.0)
        improvement = new_confidence - monitored_error.best_confidence

        print(f"      ├─ ERROR ID: {monitored_error.error_id[:8]}, old: {monitored_error.best_confidence:.3f}, new: {new_confidence:.3f}, delta: {improvement:+.3f}")

        # Проверяем достаточно ли улучшение
        if improvement >= MIN_CONFIDENCE_IMPROVEMENT:
            # Обновляем запись
            monitored_error.best_confidence = new_confidence
            monitored_error.best_anomaly_id = result.get('anomaly_id')
            monitored_error.best_problem_id = result.get('problem_id')
            monitored_error.best_warning_file_name = result.get('warning_file_name')
            monitored_error.best_warning_line_number = result.get('warning_line_number')
            monitored_error.best_warning_line_content = result.get('warning_line_content')
            monitored_error.best_severity = result.get('severity', 'high')
            monitored_error.last_updated_at = datetime.utcnow()
            monitored_error.updates_count += 1

            db.commit()
            db.refresh(monitored_error)

            # Возвращаем результат с метаданными
            return {
                **result,
                "is_update": True,
                "old_confidence": monitored_error.best_confidence - improvement,
                "new_confidence": new_confidence,
                "improvement": improvement,
                "updates_count": monitored_error.updates_count,
                "error_id": monitored_error.error_id,
                "error_timestamp": monitored_error.error_timestamp,
                "monitoring_since": monitored_error.first_analyzed_at
            }

        return None

    @staticmethod
    async def close_expired_monitored_errors(db: Session) -> List[MonitoredError]:
        """
        Закрыть просроченные мониторируемые ERROR

        Args:
            db: SQLAlchemy сессия

        Returns:
            Список закрытых MonitoredError объектов
        """
        now = datetime.utcnow()
        expired = db.query(MonitoredError).filter(
            MonitoredError.status == 'monitoring',
            MonitoredError.expires_at <= now
        ).all()

        for error in expired:
            error.status = 'closed'

        db.commit()
        return expired

    @staticmethod
    def read_new_lines(file_path: str, start_position: int = 0) -> tuple[List[str], int]:
        """
        Читать новые строки из файла начиная с определенной позиции

        Args:
            file_path: Путь к файлу
            start_position: Начальная позиция в байтах

        Returns:
            Tuple (список новых строк, новая позиция)
        """
        if not os.path.exists(file_path):
            return [], start_position

        new_lines = []
        current_position = start_position

        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                f.seek(start_position)
                new_lines = f.readlines()
                current_position = f.tell()
        except Exception as e:
            print(f"Ошибка чтения файла {file_path}: {e}")

        return new_lines, current_position

    @staticmethod
    async def analyze_realtime(
        db: Session,
        file_path: str,
        file_name: str,
        analyzer: LogAnalyzer,
        skip_error_analysis: bool = False
    ) -> Dict[str, Any]:
        """
        Анализ новых строк лога в режиме реального времени

        Args:
            db: SQLAlchemy сессия
            file_path: Путь к лог-файлу
            file_name: Имя файла для идентификации
            analyzer: Экземпляр LogAnalyzer
            skip_error_analysis: Если True, то ERROR не анализируются (только сохраняются WARNING).
                                Используется при первичной загрузке старых логов.

        Returns:
            Результаты анализа
        """
        # 1. Получаем последнюю позицию
        pos = await RealtimeLogService.get_or_create_position(db, file_name)

        # 2. Читаем только новые строки
        new_lines, new_position = RealtimeLogService.read_new_lines(
            file_path,
            pos.last_position
        )

        if not new_lines:
            return {
                "file_name": file_name,
                "new_lines_count": 0,
                "warnings_saved": 0,
                "errors_analyzed": 0,
                "results": []
            }

        # 3. Парсим новые строки (два прохода: сначала WARNING, потом ERROR)
        current_line_num = pos.last_line_number
        warnings_count = 0
        errors_count = 0
        results = []
        warnings_context_count = 0
        last_timestamp = None  # Отслеживаем timestamp последнего лога

        all_parsed = []  # Сохраняем все распарсенные логи
        error_logs = []  # Сохраняем отдельно ERROR для второго прохода

        # Первый проход: парсим и сохраняем WARNING
        for line in new_lines:
            current_line_num += 1
            parsed = analyzer._parse_log_line(line)
            parsed['line_num'] = current_line_num
            all_parsed.append(parsed)

            # Обновляем last_timestamp если есть timestamp в логе
            if parsed.get('ts'):
                last_timestamp = parsed.get('ts')

            # 4. Сохраняем WARNING для будущего контекста
            if parsed.get('level') == 'WARNING':
                await RealtimeLogService.save_warning_log(db, file_name, parsed)
                warnings_count += 1

            # Сохраняем ERROR для второго прохода
            elif parsed.get('level') == 'ERROR':
                error_logs.append(parsed)

        # Второй проход: анализируем ERROR (WARNING уже в БД)
        # Пропускаем анализ если установлен флаг skip_error_analysis (первичная загрузка)
        if not skip_error_analysis:
            for parsed in error_logs:
                # Вычисляем cutoff_time на основе timestamp ERROR (4 часа назад от ERROR)
                error_timestamp = parsed.get('ts')
                if error_timestamp:
                    cutoff_time = error_timestamp - timedelta(hours=4)
                    print(f"   🔍 ERROR timestamp: {error_timestamp}, ищем WARNING: {cutoff_time} <= timestamp <= {error_timestamp}")
                    # Получаем WARNING из ВСЕХ файлов в диапазоне [cutoff_time, error_timestamp]
                    recent_warnings = db.query(LogWarning).filter(
                        LogWarning.timestamp >= cutoff_time,
                        LogWarning.timestamp <= error_timestamp
                    ).order_by(LogWarning.timestamp.desc()).all()

                    print(f"   📊 Найдено WARNING в БД: {len(recent_warnings)}")
                    if recent_warnings:
                        for w in recent_warnings[:3]:
                            print(f"      - {w.file_name}: {w.timestamp} - {w.message[:40]}")
                else:
                    # Если timestamp не распарсился, пропускаем анализ
                    print(f"   ⚠️ ERROR без timestamp, анализ невозможен")
                    recent_warnings = []

                # Конвертируем LogWarning в формат для анализа
                warning_logs = []
                for w in recent_warnings:
                    warning_logs.append({
                        "ts": w.timestamp,
                        "level": w.level,
                        "component": w.component,
                        "message": w.message,
                        "line_num": w.line_number,
                        "full": w.line_content,
                        "file_name": w.file_name  # Добавляем имя файла источника
                    })

                warnings_context_count = len(warning_logs)

                # Анализируем ERROR с WARNING контекстом
                if warning_logs:
                    result = await RealtimeLogService._analyze_error_with_warnings(
                        error_log=parsed,
                        warning_logs=warning_logs,
                        analyzer=analyzer
                    )

                    # Сохраняем/обновляем в monitored_errors
                    monitored, is_update = await RealtimeLogService.save_or_update_monitored_error(
                        db=db,
                        file_name=file_name,
                        error_log=parsed,
                        analysis=result
                    )

                    # Если это обновление - добавляем метаданные
                    if is_update and monitored:
                        result["is_update"] = True
                        result["old_confidence"] = monitored.best_confidence - (result['score'] - monitored.best_confidence)
                        result["updates_count"] = monitored.updates_count

                    results.append(result)
                    errors_count += 1
                else:
                    # ERROR без WARNING контекста
                    result = {
                        "anomaly_id": "Unknown",
                        "problem_id": "Unknown",
                        "error_line_number": parsed.get('line_num'),
                        "error_line_content": parsed.get('full'),
                        "warning_line_number": None,
                        "warning_line_content": None,
                        "severity": "high",
                        "score": 0.0
                    }

                    # Всё равно сохраняем в monitored_errors (с низкой уверенностью)
                    await RealtimeLogService.save_or_update_monitored_error(
                        db=db,
                        file_name=file_name,
                        error_log=parsed,
                        analysis=result
                    )

                    results.append(result)
                    errors_count += 1
        else:
            # При первичной загрузке просто считаем ERROR, но не анализируем
            errors_count = len(error_logs)
            print(f"   ⏭️  Пропущено {errors_count} старых ERROR (первичная загрузка)")

        # 5. 🔄 РЕАНАЛИЗ: Если были WARNING, проверяем активные ERROR
        # Запускаем ПОСЛЕ обработки всех ERROR (они уже в monitored_errors)
        if warnings_count > 0 and not skip_error_analysis:
            print(f"\n   🔍 Обнаружено {warnings_count} новых WARNING, проверяю активные ERROR для реанализа...")
            active_errors = await RealtimeLogService.get_active_monitored_errors(db)
            print(f"   📊 Найдено активных ERROR для реанализа: {len(active_errors)}")

            if active_errors:
                # Получаем последний сохранённый WARNING из БД
                last_warning = db.query(LogWarning).order_by(
                    LogWarning.id.desc()
                ).first()

                if last_warning:
                    for monitored_error in active_errors:
                        update_result = await RealtimeLogService.reanalyze_monitored_error_with_new_warning(
                            db=db,
                            monitored_error=monitored_error,
                            new_warning=last_warning,
                            analyzer=analyzer
                        )

                        # Если обнаружено улучшение - добавляем в results
                        if update_result:
                            results.append(update_result)
                            print(f"   🔄 Обновление анализа для ERROR ID {monitored_error.error_id[:8]}... "
                                  f"({update_result['old_confidence']:.2f} → {update_result['new_confidence']:.2f})")
                else:
                    print(f"   ⚠️ Не удалось получить последний WARNING из БД")

        # 6. Обновляем позицию с timestamp последнего лога
        await RealtimeLogService.update_position(
            db, file_name, new_position, current_line_num, last_timestamp
        )

        return {
            "file_name": file_name,
            "new_lines_count": len(new_lines),
            "warnings_saved": warnings_count,
            "errors_analyzed": errors_count,
            "warnings_context_count": warnings_context_count,
            "results": results
        }

    @staticmethod
    async def _analyze_error_with_warnings(
        error_log: Dict[str, Any],
        warning_logs: List[Dict[str, Any]],
        analyzer: LogAnalyzer
    ) -> Dict[str, Any]:
        """
        Анализ ERROR с контекстом WARNING логов

        Args:
            error_log: ERROR лог
            warning_logs: Список WARNING логов за последние 4 часа
            analyzer: LogAnalyzer экземпляр

        Returns:
            Результат анализа
        """
        err_msg = (error_log.get("message") or "").lower()
        err_comp = (error_log.get("component") or "").lower()
        err_ts = error_log.get("ts")

        # Предвычисляем векторы для ошибки
        err_prob_vec = None
        if analyzer.vectorizer_prob and err_msg:
            err_prob_vec = analyzer.vectorizer_prob.transform([err_msg])

        best = {"score": -1.0, "anomaly_id": None, "problem_id": None, "warning_log": None}

        # Проходим по всем WARNING и ищем лучшее совпадение
        for warn in warning_logs:
            warn_msg = (warn.get("message") or "").lower()
            warn_comp = (warn.get("component") or "").lower()
            warn_ts = warn.get("ts")

            # 1. Ищем прямые совпадения anomaly_text
            candidate_rows = []
            for atext, rows in analyzer.anomaly_to_problems.items():
                if atext and atext in warn_msg:
                    candidate_rows.extend(rows)

            # 2. TF-IDF по anomaly_texts
            if not candidate_rows and analyzer.vectorizer_anom is not None:
                warn_vec_an = analyzer.vectorizer_anom.transform([warn_msg])
                sims = cosine_similarity(warn_vec_an, analyzer.anom_vectors)[0]
                top_idx = np.argsort(sims)[-analyzer.TOPK_ANOM:][::-1]
                for idx in top_idx:
                    if sims[idx] >= analyzer.ANOM_SIM_THRESH:
                        a_text = analyzer.all_anom_texts[idx]
                        candidate_rows.extend(analyzer.anomaly_to_problems.get(a_text, []))

            # 3. Fallback warn->problem
            if not candidate_rows and analyzer.vectorizer_prob:
                warn_vec_prob = analyzer.vectorizer_prob.transform([warn_msg])
                sims = cosine_similarity(warn_vec_prob, analyzer.prob_vectors)[0]
                best_idx = int(np.argmax(sims))
                if sims[best_idx] >= analyzer.TFIDF_PROB_THRESH:
                    # добавляем top K problems как кандидатов (anomaly_id unknown)
                    topk = np.argsort(sims)[-analyzer.TOPK_ANOM:][::-1]
                    for idx in topk:
                        if sims[idx] >= analyzer.TFIDF_PROB_THRESH:
                            pid = analyzer.problem_ids[idx]
                            candidate_rows.append({
                                "anomaly_id": "Unknown",
                                "problem_id": pid,
                                "problem_text": analyzer.problem_texts_map[pid]
                            })

            if not candidate_rows:
                continue

            # Уникализируем
            uniq = {}
            for c in candidate_rows:
                key = (c.get("anomaly_id", "Unknown"), c["problem_id"])
                if key not in uniq:
                    uniq[key] = c
            candidate_rows = list(uniq.values())

            # Скоринг
            warn_vec_prob = None
            if analyzer.vectorizer_prob:
                warn_vec_prob = analyzer.vectorizer_prob.transform([warn_msg])

            for crow in candidate_rows:
                pid = crow["problem_id"]
                aid = crow.get("anomaly_id", "Unknown")
                pid_idx = analyzer.pid_to_idx.get(pid, None)

                if pid_idx is None:
                    continue

                sim_warn_prob = float(cosine_similarity(warn_vec_prob, analyzer.prob_vectors[pid_idx])[0][0]) if warn_vec_prob is not None else 0.0
                sim_err_prob = float(cosine_similarity(err_prob_vec, analyzer.prob_vectors[pid_idx])[0][0]) if err_prob_vec is not None else 0.0
                comp_match = 1.0 if (warn_comp and err_comp and warn_comp == err_comp) else 0.0
                ts_sim = analyzer._time_score(warn_ts, err_ts) if warn_ts and err_ts else 0.0

                score = (analyzer.W_WARN_PROB * sim_warn_prob +
                        analyzer.W_ERR_PROB * sim_err_prob +
                        analyzer.W_COMP * comp_match +
                        analyzer.W_TIME * ts_sim)

                if score > best["score"]:
                    best.update({
                        "score": score,
                        "anomaly_id": aid,
                        "problem_id": pid,
                        "warning_log": warn
                    })

        # Формируем результат
        warning_log = best.get("warning_log")
        return {
            "anomaly_id": best.get("anomaly_id", "Unknown"),
            "problem_id": best.get("problem_id", "Unknown"),
            "error_line_number": error_log.get('line_num'),
            "error_line_content": error_log.get('full'),
            "warning_line_number": warning_log.get('line_num') if warning_log else None,
            "warning_line_content": warning_log.get('full') if warning_log else None,
            "warning_file_name": warning_log.get('file_name') if warning_log else None,
            "severity": "high",
            "score": best.get("score", 0.0)
        }
