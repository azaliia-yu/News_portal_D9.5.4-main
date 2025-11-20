from celery import shared_task
from django.conf import settings
from django.template.loader import render_to_string
from django.core.mail import EmailMultiAlternatives
from .models import Post, Category, PostCategory, User, UserSubcribes, Mail, Comment
import time
from django.http import HttpResponse
from datetime import datetime
from datetime import timezone
from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed
import logging

# Использовать специальные логгеры для многопоточности
multithreading_logger = logging.getLogger('multithreading')
performance_logger = logging.getLogger('performance')
logger = logging.getLogger(__name__)

@shared_task
def test_sleep():
    time.sleep(10)
    HttpResponse('Sleep task')

@shared_task
def hello_world():
    print("Hello world async")

@shared_task
def test_comments(post_id, user_id):
    time.sleep(10)
    post_date = Post.objects.get(id=post_id).create_time
    Comment.objects.create(user_id=user_id, comment_text=f'This is a comment created later than'\
                          f'{datetime.now(tz=timezone.utc)-post_date}',\
                          post_id=post_id)

# Функция отправки уведомлений о выходе новой статьи подписчикам категорий
@shared_task
def send_notify_to_subscribers(instance_id):
    start_time = time.time()
    
    multithreading_logger.info(f"=== НАЧАЛО МНОГОПОТОЧНОЙ РАССЫЛКИ ДЛЯ ПОСТА {instance_id} ===")
    
    # Извлечение данных пользователей, подписанных на категории, к которым относится созданная публикация
    post = (Post.objects.filter(pk=instance_id).prefetch_related('category').values(\
            'title', 'content', 'category__subscribers__id',\
            'category__subscribers__email', 'category__subscribers__username'))

    # Формировние списка подисчиков через set во избежание дублирования
    subcriber_list = set([(item['category__subscribers__id'],\
                         item['category__subscribers__email'],\
                         item['category__subscribers__username'])\
                         for item in post])
    
    multithreading_logger.info(f'Найдено подписчиков: {len(subcriber_list)}')
    title, content = post[0]['title'], post[0]['content']
    multithreading_logger.info(f'Рассылка поста: "{title}"')

    def send_single_email(subscriber_data):
        user_id, email, username = subscriber_data
        try:
            html = render_to_string('flatpages/mail/send_html_mail.html',\
                    {'post_title': title, 'username': username,\
                     'post_content': content, 'post_pk': instance_id})
            subject = f'Выход статьи с названием "{title}"'
            msg = EmailMultiAlternatives(subject=subject,\
                    body=html,\
                    from_email=settings.DEFAULT_FROM_EMAIL,\
                    to=[f'{email}'])
            msg.attach_alternative(html, 'text/html')
            msg.send()
            Mail.objects.create(message=html, recepients_id=user_id, subject=subject)
            multithreading_logger.debug(f"Уведомление отправлено на {email}")
            return True
        except Exception as e:
            multithreading_logger.error(f"Ошибка отправки на {email}: {str(e)}")
            return False

    # Многопоточная отправка
    success_count = 0
    completed_count = 0
    total_count = len(subcriber_list)
    
    multithreading_logger.info(f"Запуск многопоточной отправки с 10 потоками")
    
    with ThreadPoolExecutor(max_workers=10) as executor:
        future_to_email = {executor.submit(send_single_email, subscriber): subscriber 
                          for subscriber in subcriber_list}
        
        for future in as_completed(future_to_email):
            completed_count += 1
            try:
                if future.result():
                    success_count += 1
                # Логирование прогресса каждые 10%
                if completed_count % max(1, total_count // 10) == 0:
                    progress = (completed_count / total_count) * 100
                    multithreading_logger.info(f"Прогресс рассылки: {progress:.1f}% ({completed_count}/{total_count})")
            except Exception as e:
                multithreading_logger.error(f"Ошибка в потоке: {e}")

    end_time = time.time()
    duration = end_time - start_time
    
    performance_logger.info(f"Многопоточная рассылка завершена", 
                           extra={'duration': duration})
    
    multithreading_logger.info(f"Рассылка завершена за {duration:.2f} секунд. "
                f"Успешно: {success_count}, Всего: {total_count}, "
                f"Скорость: {total_count/duration:.2f} писем/сек")
    
    return success_count

# Еженедельная рассылка уведомлений о последних публикациях за неделю
@shared_task
def weekly_mailing():
    start_time = time.time()
    multithreading_logger.info("=== НАЧАЛО ЕЖЕНЕДЕЛЬНОЙ МНОГОПОТОЧНОЙ РАССЫЛКИ ===")
    
    delta = datetime.now(timezone.utc) - timedelta(days=7)
    posts = (Post.objects.filter(create_time__gte=delta).prefetch_related('category').\
            values('pk', 'title', 'category__subscribers__email',\
                   'category__subscribers__username'))
    
    multithreading_logger.info(f"Найдено постов за неделю: {len(posts)}")

    kwg = dict()
    for post in posts:
        email, username = post['category__subscribers__email'], post['category__subscribers__username']

        # Ключ словаря представляет собой формат 'email/username'
        key = f'{email}/{username}'
        if key not in kwg:
            kwg[key] = set()
        kwg[key].add((post['pk'], post['title']))

    multithreading_logger.info(f"Сформировано групп для рассылки: {len(kwg)}")

    def send_weekly_email(item):
        k, v = item
        email, username = k.split('/')
        
        try:
            html = render_to_string('flatpages/mail/scheduler_message.html',\
                    {'username': username, 'post': v})
            msg = EmailMultiAlternatives(subject='Список публикаций за неделю для подписчиков ',\
                    body='',\
                    from_email=settings.DEFAULT_FROM_EMAIL,\
                    to=[f'{email}'])
            msg.attach_alternative(html, 'text/html')
            msg.send()
            multithreading_logger.debug(f"Weekly mailing sent to {email}")
            return True
        except Exception as e:
            multithreading_logger.error(f"Ошибка отправки weekly mailing на {email}: {str(e)}")
            return False

    # Многопоточная отправка
    success_count = 0
    completed_count = 0
    total_count = len(kwg)
    
    multithreading_logger.info(f"Запуск многопоточной еженедельной рассылки с 8 потоками")
    
    with ThreadPoolExecutor(max_workers=8) as executor:
        future_to_email = {executor.submit(send_weekly_email, item): item 
                          for item in kwg.items()}
        
        for future in as_completed(future_to_email):
            completed_count += 1
            try:
                if future.result():
                    success_count += 1
                # Логирование прогресса каждые 10%
                if completed_count % max(1, total_count // 10) == 0:
                    progress = (completed_count / total_count) * 100
                    multithreading_logger.info(f"Прогресс еженедельной рассылки: {progress:.1f}% ({completed_count}/{total_count})")
            except Exception as e:
                multithreading_logger.error(f"Ошибка в потоке weekly mailing: {e}")

    end_time = time.time()
    duration = end_time - start_time
    
    performance_logger.info(f"Еженедельная многопоточная рассылка завершена", 
                           extra={'duration': duration})
    
    multithreading_logger.info(f"Weekly mailing completed in {duration:.2f} seconds. "
                f"Successful: {success_count}, Total: {total_count}, "
                f"Speed: {total_count/duration:.2f} emails/sec")
    
    return success_count


# Задача для тестирования производительности
@shared_task
def run_performance_comparison(record_count=300):
    """Задача Celery для запуска сравнения производительности"""
    from django.core.management import call_command
    from io import StringIO
    import sys
    
    logger.info(f"Запуск сравнения производительности для {record_count} записей")
    
    # Перенаправляем вывод для захвата результатов
    old_stdout = sys.stdout
    sys.stdout = captured_output = StringIO()
    
    try:
        call_command('performance_test', f'--record-count={record_count}')
        output = captured_output.getvalue()
        
        # Логируем результаты
        logger.info(f"Результаты тестирования:\n{output}")
        
        return {
            'status': 'completed',
            'output': output,
            'record_count': record_count
        }
    except Exception as e:
        logger.error(f"Ошибка при выполнении тестирования: {e}")
        return {
            'status': 'error',
            'error': str(e)
        }
    finally:
        sys.stdout = old_stdout

@shared_task
def test_mailing_performance(subscriber_count=300):
    """Задача для тестирования производительности рассылки"""
    from django.core.management import call_command
    from io import StringIO
    import sys
    
    logger.info(f"Запуск тестирования рассылки для {subscriber_count} подписчиков")
    
    # Перенаправляем вывод для захвата результатов
    old_stdout = sys.stdout
    sys.stdout = captured_output = StringIO()
    
    try:
        call_command('test_mailing_performance', f'--subscriber-count={subscriber_count}')
        output = captured_output.getvalue()
        
        # Логируем результаты
        logger.info(f"Результаты тестирования рассылки:\n{output}")
        
        return {
            'status': 'completed',
            'output': output,
            'subscriber_count': subscriber_count
        }
    except Exception as e:
        logger.error(f"Ошибка при тестировании рассылки: {e}")
        return {
            'status': 'error',
            'error': str(e)
        }
    finally:
        sys.stdout = old_stdout

@shared_task
def test_rating_performance(author_count=50, posts_per_author=10, comments_per_post=5):
    """Задача для тестирования производительности обновления рейтинга"""
    from django.core.management import call_command
    from io import StringIO
    import sys

    logger.info(f"Запуск тестирования обновления рейтинга для {author_count} авторов")

    # Перенаправляем вывод для захвата результатов
    old_stdout = sys.stdout
    sys.stdout = captured_output = StringIO()

    try:
        call_command('test_rating_performance', 
                     f'--author-count={author_count}',
                     f'--posts-per-author={posts_per_author}',
                     f'--comments-per-post={comments_per_post}')
        output = captured_output.getvalue()

        # Логируем результаты
        logger.info(f"Результаты тестирования обновления рейтинга:\n{output}")

        return {
            'status': 'completed',
            'output': output,
            'author_count': author_count,
            'posts_per_author': posts_per_author,
            'comments_per_post': comments_per_post
        }
    except Exception as e:
        logger.error(f"Ошибка при тестировании обновления рейтинга: {e}")
        return {
            'status': 'error',
            'error': str(e)
        }
    finally:
        sys.stdout = old_stdout

@shared_task
def compare_all_performance_tests():
    """Сравнение всех многопоточных улучшений"""
    results = {}

    # Тестируем рассылку
    mailing_result = test_mailing_performance.delay(300)
    results['mailing'] = mailing_result.get(timeout=300)

    # Тестируем массовое создание
    creation_result = run_performance_comparison.delay(300)
    results['creation'] = creation_result.get(timeout=300)

    # Тестируем обновление рейтинга
    rating_result = test_rating_performance.delay(50, 10, 5)
    results['rating'] = rating_result.get(timeout=300)

    return results