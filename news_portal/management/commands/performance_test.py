from django.core.management.base import BaseCommand, CommandError
from django.contrib.auth.models import User
from news_portal.models import Author, Category, Post
import time
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
import logging
from django.db import transaction
from django.db.models.signals import m2m_changed
from news_portal import signals

logger = logging.getLogger(__name__)

class PerformanceTest:
    def __init__(self):
        self.author = None
        self.category = None
        self.setup_test_data()
    
    def setup_test_data(self):
        """Создание тестовых данных"""
        try:
            # Создаем тестового пользователя и автора
            user, created = User.objects.get_or_create(
                username='test_performance_user',
                defaults={'email': 'test@test.com', 'password': 'testpass123'}
            )
            self.author, created = Author.objects.get_or_create(user=user)
            
            # Создаем тестовую категорию
            self.category, created = Category.objects.get_or_create(
                category='Performance Test Category'
            )
            logger.info("Тестовые данные созданы успешно")
        except Exception as e:
            logger.error(f"Ошибка создания тестовых данных: {e}")
            raise

    def create_single_post(self, post_number):
        """Создание одного поста БЕЗ сигналов"""
        try:
            with transaction.atomic():
                # Создаем пост напрямую, минуя сигналы
                post = Post.objects.create(
                    author=self.author,
                    title=f'Performance Test Post {post_number}',
                    content=f'This is test content for post {post_number}. ' * 10,
                    postType='NS'
                )
                # Добавляем категорию напрямую в through-модель
                from news_portal.models import PostCategory
                PostCategory.objects.create(post=post, category=self.category)
            return True
        except Exception as e:
            logger.error(f"Ошибка создания поста {post_number}: {e}")
            return False

class Command(BaseCommand):
    help = 'Тестирование производительности при создании 300 записей с многопоточностью и без'

    def add_arguments(self, parser):
        parser.add_argument(
            '--record-count',
            type=int,
            default=300,
            help='Количество записей для создания (по умолчанию 300)'
        )

    def handle(self, *args, **options):
        # ОТКЛЮЧАЕМ СИГНАЛЫ перед началом тестирования
        self.disable_signals()
        
        try:
            record_count = options['record_count']
            tester = PerformanceTest()
            
            self.stdout.write(
                self.style.SUCCESS(
                    f'=== НАЧАЛО ТЕСТА ПРОИЗВОДИТЕЛЬНОСТИ ДЛЯ {record_count} ЗАПИСЕЙ ==='
                )
            )
            
            # Тест 1: Последовательное создание
            self.stdout.write(
                self.style.WARNING('ТЕСТ 1: Последовательное создание записей...')
            )
            sequential_time, sequential_success = self.test_sequential_creation(
                tester, record_count
            )
            
            # Тест 2: Многопоточное создание (5 потоков)
            self.stdout.write(
                self.style.WARNING('ТЕСТ 2: Многопоточное создание (5 потоков)...')
            )
            threaded_5_time, threaded_5_success = self.test_threaded_creation(
                tester, record_count, 5
            )
            
            # Тест 3: Многопоточное создание (10 потоков)
            self.stdout.write(
                self.style.WARNING('ТЕСТ 3: Многопоточное создание (10 потоков)...')
            )
            threaded_10_time, threaded_10_success = self.test_threaded_creation(
                tester, record_count, 10
            )
            
            # Вывод результатов
            self.print_results(
                record_count,
                sequential_time, sequential_success,
                threaded_5_time, threaded_5_success,
                threaded_10_time, threaded_10_success
            )
            
            # Очистка тестовых данных
            self.cleanup_test_data(tester)
            
        except Exception as e:
            logger.error(f"Ошибка при выполнении теста: {e}")
            self.stdout.write(self.style.ERROR(f"Ошибка: {e}"))
        finally:
            # ВКЛЮЧАЕМ СИГНАЛЫ обратно
            self.enable_signals()

    def disable_signals(self):
        """Отключение сигналов, которые используют Celery"""
        from news_portal import signals as news_signals
        from django.db.models.signals import m2m_changed
        from news_portal.models import PostCategory
        
        # Отключаем сигнал, который вызывает Celery задачи
        m2m_changed.disconnect(news_signals.notify_m2m_changed, sender=PostCategory)
        logger.info("Сигналы отключены для тестирования")

    def enable_signals(self):
        """Включение сигналов обратно"""
        from news_portal import signals as news_signals
        from django.db.models.signals import m2m_changed
        from news_portal.models import PostCategory
        
        # Включаем сигнал обратно
        m2m_changed.connect(news_signals.notify_m2m_changed, sender=PostCategory)
        logger.info("Сигналы включены обратно")

    def test_sequential_creation(self, tester, count):
        """Последовательное создание записей"""
        start_time = time.time()
        success_count = 0
        
        for i in range(count):
            if tester.create_single_post(i):
                success_count += 1
            # Логируем прогресс каждые 50 записей
            if (i + 1) % 50 == 0:
                logger.info(f"Последовательное создание: {i + 1}/{count} записей")
                self.stdout.write(f"   Создано {i + 1}/{count} записей...")
        
        end_time = time.time()
        duration = end_time - start_time
        
        logger.info(
            f"ПОСЛЕДОВАТЕЛЬНО: Создано {success_count}/{count} записей за {duration:.2f} секунд "
            f"({count/duration:.2f} записей/секунду)"
        )
        
        return duration, success_count

    def test_threaded_creation(self, tester, count, max_workers):
        """Многопоточное создание записей"""
        start_time = time.time()
        
        def worker(post_number):
            result = tester.create_single_post(post_number)
            return result
        
        success_count = 0
        completed_count = 0
        
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            # Отправляем все задачи
            future_to_post = {
                executor.submit(worker, i): i for i in range(count)
            }
            
            # Собираем результаты
            for future in as_completed(future_to_post):
                completed_count += 1
                if future.result():
                    success_count += 1
                
                # Логируем прогресс каждые 50 записей
                if completed_count % 50 == 0:
                    logger.info(
                        f"Многопоточное создание ({max_workers} потоков): "
                        f"{completed_count}/{count} записей"
                    )
                    self.stdout.write(f"   Создано {completed_count}/{count} записей...")
        
        end_time = time.time()
        duration = end_time - start_time
        
        logger.info(
            f"МНОГОПОТОЧНО ({max_workers} потоков): Создано {success_count}/{count} записей "
            f"за {duration:.2f} секунд ({count/duration:.2f} записей/секунду)"
        )
        
        return duration, success_count

    def print_results(self, total_count, seq_time, seq_success, 
                     thread5_time, thread5_success, thread10_time, thread10_success):
        """Вывод сравнительных результатов"""
        
        self.stdout.write("\n" + "="*80)
        self.stdout.write(self.style.SUCCESS("РЕЗУЛЬТАТЫ ТЕСТИРОВАНИЯ"))
        self.stdout.write("="*80)
        
        # Результаты последовательного создания
        self.stdout.write(
            self.style.WARNING(
                f"1. ПОСЛЕДОВАТЕЛЬНОЕ СОЗДАНИЕ:\n"
                f"   Время: {seq_time:.2f} сек\n"
                f"   Успешно: {seq_success}/{total_count}\n"
                f"   Скорость: {total_count/seq_time:.2f} записей/сек"
            )
        )
        
        # Результаты многопоточного создания (5 потоков)
        improvement_5 = ((seq_time - thread5_time) / seq_time) * 100
        self.stdout.write(
            self.style.WARNING(
                f"\n2. МНОГОПОТОЧНОЕ СОЗДАНИЕ (5 потоков):\n"
                f"   Время: {thread5_time:.2f} сек\n"
                f"   Успешно: {thread5_success}/{total_count}\n"
                f"   Скорость: {total_count/thread5_time:.2f} записей/сек\n"
                f"   УЛУЧШЕНИЕ: {improvement_5:+.1f}%"
            )
        )
        
        # Результаты многопоточного создания (10 потоков)
        improvement_10 = ((seq_time - thread10_time) / seq_time) * 100
        self.stdout.write(
            self.style.WARNING(
                f"\n3. МНОГОПОТОЧНОЕ СОЗДАНИЕ (10 потоков):\n"
                f"   Время: {thread10_time:.2f} сек\n"
                f"   Успешно: {thread10_success}/{total_count}\n"
                f"   Скорость: {total_count/thread10_time:.2f} записей/сек\n"
                f"   УЛУЧШЕНИЕ: {improvement_10:+.1f}%"
            )
        )
        
        # Сводная таблица
        self.stdout.write("\n" + self.style.SUCCESS("СВОДНАЯ ТАБЛИЦА:"))
        self.stdout.write("-" * 80)
        self.stdout.write("Метод              | Время (сек) | Скорость (записей/сек) | Улучшение")
        self.stdout.write("-" * 80)
        self.stdout.write(f"Последовательный   | {seq_time:11.2f} | {total_count/seq_time:23.2f} | -")
        self.stdout.write(f"Многопоточный (5)  | {thread5_time:11.2f} | {total_count/thread5_time:23.2f} | {improvement_5:+.1f}%")
        self.stdout.write(f"Многопоточный (10) | {thread10_time:11.2f} | {total_count/thread10_time:23.2f} | {improvement_10:+.1f}%")
        
        # Рекомендации
        self.stdout.write("\n" + self.style.SUCCESS("РЕКОМЕНДАЦИИ:"))
        if improvement_10 > 20:
            self.stdout.write("✓ Многопоточность дает значительное улучшение производительности")
            self.stdout.write("✓ Рекомендуется использовать для массовых операций")
        elif improvement_10 > 0:
            self.stdout.write("○ Многопоточность дает небольшое улучшение")
            self.stdout.write("○ Можно использовать для некритичных по времени операций")
        else:
            self.stdout.write("✗ Многопоточность не дает преимуществ или ухудшает производительность")
            self.stdout.write("✗ Возможны проблемы с блокировками БД")

    def cleanup_test_data(self, tester):
        """Очистка тестовых данных"""
        try:
            # Удаляем созданные тестовые посты
            Post.objects.filter(author=tester.author).delete()
            logger.info("Тестовые данные очищены")
            self.stdout.write(self.style.SUCCESS("Тестовые данные очищены"))
        except Exception as e:
            logger.error(f"Ошибка при очистке тестовых данных: {e}")
            self.stdout.write(self.style.ERROR(f"Ошибка при очистке: {e}"))