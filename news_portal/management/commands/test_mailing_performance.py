from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from news_portal.models import Author, Category, Post, UserSubcribes
import time
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from django.db import transaction

logger = logging.getLogger(__name__)

class Command(BaseCommand):
    help = 'Тестирование производительности многопоточной рассылки уведомлений'

    def add_arguments(self, parser):
        parser.add_argument(
            '--subscriber-count',
            type=int,
            default=300,
            help='Количество подписчиков для тестирования (по умолчанию 300)'
        )

    def handle(self, *args, **options):
        subscriber_count = options['subscriber_count']
        
        self.stdout.write(
            self.style.SUCCESS(
                f'=== ТЕСТИРОВАНИЕ РАССЫЛКИ ДЛЯ {subscriber_count} ПОДПИСЧИКОВ ==='
            )
        )
        
        # ВРЕМЕННО отключаем сигналы, чтобы избежать вызова Celery задач
        from django.db.models.signals import m2m_changed
        from news_portal import signals
        
        # Отключаем сигнал, который вызывает рассылку
        m2m_changed.disconnect(signals.notify_m2m_changed, sender=Post.category.through)
        
        try:
            # Создаем тестовые данные
            test_data = self.create_test_data(subscriber_count)
            
            if not test_data:
                self.stdout.write(self.style.ERROR('Ошибка создания тестовых данных'))
                return
                
            post, subscribers = test_data
            
            # Тест 1: Последовательная рассылка
            self.stdout.write(self.style.WARNING('ТЕСТ 1: Последовательная рассылка...'))
            sequential_time = self.test_sequential_mailing(post, subscribers)
            
            # Тест 2: Многопоточная рассылка
            self.stdout.write(self.style.WARNING('ТЕСТ 2: Многопоточная рассылка...'))
            threaded_time = self.test_threaded_mailing(post, subscribers)
            
            # Вывод результатов
            self.print_results(subscriber_count, sequential_time, threaded_time)
            
        finally:
            # Восстанавливаем сигнал
            m2m_changed.connect(signals.notify_m2m_changed, sender=Post.category.through)
            
        # Очистка тестовых данных
        self.cleanup_test_data(post, subscribers)

    def create_test_data(self, subscriber_count):
        """Создание тестовых данных: поста и подписчиков"""
        try:
            # Создаем тестового пользователя и автора
            author_user, created = User.objects.get_or_create(
                username='test_mailing_user',
                defaults={'email': 'author@test.com', 'password': 'testpass123'}
            )
            author, created = Author.objects.get_or_create(user=author_user)
            
            # Создаем тестовую категорию
            category, created = Category.objects.get_or_create(
                category='Mailing Test Category'
            )
            
            # Создаем тестовый пост БЕЗ вызова сигналов
            with transaction.atomic():
                post = Post.objects.create(
                    author=author,
                    title='Test Post for Mailing Performance',
                    content='This is a test post content for mailing performance testing. ' * 10,
                    postType='NS'
                )
                # Добавляем категорию напрямую, минуя сигналы
                post.category.add(category)
            
            # Создаем тестовых подписчиков
            subscribers = []
            for i in range(subscriber_count):
                user, created = User.objects.get_or_create(
                    username=f'test_subscriber_{i}',
                    defaults={'email': f'subscriber_{i}@test.com', 'password': 'testpass123'}
                )
                UserSubcribes.objects.get_or_create(subcribe=user, category=category)
                subscribers.append(user)
            
            self.stdout.write(self.style.SUCCESS(f'Создано {len(subscribers)} тестовых подписчиков'))
            return post, subscribers
            
        except Exception as e:
            logger.error(f"Ошибка создания тестовых данных: {e}")
            return None

    def test_sequential_mailing(self, post, subscribers):
        """Последовательная рассылка уведомлений"""
        from django.template.loader import render_to_string
        from django.core.mail import EmailMultiAlternatives
        from django.conf import settings
        
        start_time = time.time()
        success_count = 0
        
        def send_single_email(subscriber):
            try:
                # Имитация отправки email (в реальности здесь был бы реальный email)
                html_content = render_to_string(
                    'flatpages/mail/send_html_mail.html',
                    {
                        'post_title': post.title,
                        'username': subscriber.username,
                        'post_content': post.content[:100],
                        'post_pk': post.pk
                    }
                )
                # В реальном коде здесь бы отправлялось письмо
                # msg = EmailMultiAlternatives(...)
                # msg.send()
                
                # Имитация времени отправки email (50-150ms)
                time.sleep(0.05 + 0.1 * (hash(subscriber.username) % 100 / 100))
                
                return True
            except Exception as e:
                logger.error(f"Ошибка отправки для {subscriber.username}: {e}")
                return False
        
        # Последовательная отправка
        for i, subscriber in enumerate(subscribers):
            if send_single_email(subscriber):
                success_count += 1
            
            if (i + 1) % 50 == 0:
                self.stdout.write(f"   Отправлено {i + 1}/{len(subscribers)} уведомлений...")
        
        end_time = time.time()
        duration = end_time - start_time
        
        logger.info(
            f"ПОСЛЕДОВАТЕЛЬНАЯ РАССЫЛКА: Отправлено {success_count}/{len(subscribers)} "
            f"за {duration:.2f} секунд ({len(subscribers)/duration:.2f} уведомлений/секунду)"
        )
        
        return duration

    def test_threaded_mailing(self, post, subscribers):
        """Многопоточная рассылка уведомлений"""
        from django.template.loader import render_to_string
        from django.core.mail import EmailMultiAlternatives
        from django.conf import settings
        
        start_time = time.time()
        
        def send_single_email(subscriber):
            try:
                # Имитация отправки email (в реальности здесь был бы реальный email)
                html_content = render_to_string(
                    'flatpages/mail/send_html_mail.html',
                    {
                        'post_title': post.title,
                        'username': subscriber.username,
                        'post_content': post.content[:100],
                        'post_pk': post.pk
                    }
                )
                # В реальном коде здесь бы отправлялось письмо
                # msg = EmailMultiAlternatives(...)
                # msg.send()
                
                # Имитация времени отправки email (50-150ms)
                time.sleep(0.05 + 0.1 * (hash(subscriber.username) % 100 / 100))
                
                return True
            except Exception as e:
                logger.error(f"Ошибка отправки для {subscriber.username}: {e}")
                return False
        
        # Многопоточная отправка
        success_count = 0
        completed_count = 0
        
        with ThreadPoolExecutor(max_workers=10) as executor:
            # Отправляем все задачи
            future_to_subscriber = {
                executor.submit(send_single_email, subscriber): subscriber 
                for subscriber in subscribers
            }
            
            # Собираем результаты
            for future in as_completed(future_to_subscriber):
                completed_count += 1
                if future.result():
                    success_count += 1
                
                if completed_count % 50 == 0:
                    self.stdout.write(f"   Отправлено {completed_count}/{len(subscribers)} уведомлений...")
        
        end_time = time.time()
        duration = end_time - start_time
        
        logger.info(
            f"МНОГОПОТОЧНАЯ РАССЫЛКА: Отправлено {success_count}/{len(subscribers)} "
            f"за {duration:.2f} секунд ({len(subscribers)/duration:.2f} уведомлений/секунду)"
        )
        
        return duration

    def print_results(self, subscriber_count, sequential_time, threaded_time):
        """Вывод сравнительных результатов"""
        
        self.stdout.write("\n" + "="*80)
        self.stdout.write(self.style.SUCCESS("РЕЗУЛЬТАТЫ ТЕСТИРОВАНИЯ РАССЫЛКИ"))
        self.stdout.write("="*80)
        
        # Расчет улучшения
        improvement = ((sequential_time - threaded_time) / sequential_time) * 100
        
        # Результаты последовательной рассылки
        self.stdout.write(
            self.style.WARNING(
                f"1. ПОСЛЕДОВАТЕЛЬНАЯ РАССЫЛКА:\n"
                f"   Время: {sequential_time:.2f} сек\n"
                f"   Подписчиков: {subscriber_count}\n"
                f"   Скорость: {subscriber_count/sequential_time:.2f} уведомлений/сек"
            )
        )
        
        # Результаты многопоточной рассылки
        self.stdout.write(
            self.style.WARNING(
                f"\n2. МНОГОПОТОЧНАЯ РАССЫЛКА (10 потоков):\n"
                f"   Время: {threaded_time:.2f} сек\n"
                f"   Подписчиков: {subscriber_count}\n"
                f"   Скорость: {subscriber_count/threaded_time:.2f} уведомлений/сек\n"
                f"   УЛУЧШЕНИЕ: {improvement:+.1f}%"
            )
        )
        
        # Сводная таблица
        self.stdout.write("\n" + self.style.SUCCESS("СВОДНАЯ ТАБЛИЦА:"))
        self.stdout.write("-" * 80)
        self.stdout.write("Метод              | Время (сек) | Скорость (уведомлений/сек) | Улучшение")
        self.stdout.write("-" * 80)
        self.stdout.write(f"Последовательный   | {sequential_time:11.2f} | {subscriber_count/sequential_time:27.2f} | -")
        self.stdout.write(f"Многопоточный (10) | {threaded_time:11.2f} | {subscriber_count/threaded_time:27.2f} | {improvement:+.1f}%")
        
        # Рекомендации
        self.stdout.write("\n" + self.style.SUCCESS("РЕКОМЕНДАЦИИ:"))
        if improvement > 50:
            self.stdout.write("✓ Многопоточность дает ОЧЕНЬ значительное улучшение для рассылки")
            self.stdout.write("✓ Обязательно использовать многопоточность для email-рассылок")
        elif improvement > 20:
            self.stdout.write("✓ Многопоточность дает значительное улучшение для рассылки")
            self.stdout.write("✓ Рекомендуется использовать многопоточность для email-рассылок")
        elif improvement > 0:
            self.stdout.write("○ Многопоточность дает небольшое улучшение")
            self.stdout.write("○ Можно использовать для некритичных по времени рассылок")
        else:
            self.stdout.write("✗ Многопоточность не дает преимуществ для рассылки")
            self.stdout.write("✗ Возможны проблемы с блокировками или ограничениями SMTP")

    def cleanup_test_data(self, post, subscribers):
        """Очистка тестовых данных"""
        try:
            # Удаляем тестовых подписчиков
            for subscriber in subscribers:
                UserSubcribes.objects.filter(subcribe=subscriber).delete()
                subscriber.delete()
            
            # Удаляем тестовый пост и автора
            post.delete()
            Author.objects.filter(user__username='test_mailing_user').delete()
            User.objects.filter(username='test_mailing_user').delete()
            Category.objects.filter(category='Mailing Test Category').delete()
            
            self.stdout.write(self.style.SUCCESS("Тестовые данные очищены"))
        except Exception as e:
            logger.error(f"Ошибка при очистке тестовых данных: {e}")
            self.stdout.write(self.style.ERROR(f"Ошибка при очистке: {e}"))