from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from news_portal.models import Author, Post, Comment
import time
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed

logger = logging.getLogger(__name__)

class Command(BaseCommand):
    help = 'Тестирование производительности обновления рейтинга авторов'

    def add_arguments(self, parser):
        parser.add_argument(
            '--author-count',
            type=int,
            default=50,
            help='Количество авторов для тестирования (по умолчанию 50)'
        )
        parser.add_argument(
            '--posts-per-author',
            type=int,
            default=10,
            help='Количество постов на автора (по умолчанию 10)'
        )
        parser.add_argument(
            '--comments-per-post',
            type=int,
            default=5,
            help='Количество комментариев на пост (по умолчанию 5)'
        )

    def handle(self, *args, **options):
        author_count = options['author_count']
        posts_per_author = options['posts_per_author']
        comments_per_post = options['comments_per_post']

        self.stdout.write(
            self.style.SUCCESS(
                f'=== ТЕСТИРОВАНИЕ ОБНОВЛЕНИЯ РЕЙТИНГА ДЛЯ {author_count} АВТОРОВ ==='
            )
        )

        # Создаем тестовые данные
        authors = self.create_test_data(author_count, posts_per_author, comments_per_post)

        if not authors:
            self.stdout.write(self.style.ERROR('Ошибка создания тестовых данных'))
            return

        # Тест 1: Последовательное обновление рейтинга
        self.stdout.write(self.style.WARNING('ТЕСТ 1: Последовательное обновление рейтинга...'))
        sequential_time = self.test_sequential_rating_update(authors)

        # Тест 2: Многопоточное обновление рейтинга
        self.stdout.write(self.style.WARNING('ТЕСТ 2: Многопоточное обновление рейтинга...'))
        threaded_time = self.test_threaded_rating_update(authors)

        # Вывод результатов
        self.print_results(author_count, sequential_time, threaded_time)

        # Очистка тестовых данных
        self.cleanup_test_data(authors)

    def create_test_data(self, author_count, posts_per_author, comments_per_post):
        """Создание тестовых данных: авторов, постов и комментариев"""
        try:
            authors = []
            for i in range(author_count):
                user, created = User.objects.get_or_create(
                    username=f'test_author_{i}',
                    defaults={'email': f'author_{i}@test.com', 'password': 'testpass123'}
                )
                author, created = Author.objects.get_or_create(user=user)
                authors.append(author)

                # Создаем посты для автора
                for j in range(posts_per_author):
                    post = Post.objects.create(
                        author=author,
                        title=f'Test Post {j} by {user.username}',
                        content='Test content for rating performance testing.',
                        postType='NS'
                    )

                    # Создаем комментарии к посту
                    for k in range(comments_per_post):
                        comment_user, created = User.objects.get_or_create(
                            username=f'test_commenter_{i}_{j}_{k}',
                            defaults={'email': f'commenter_{i}_{j}_{k}@test.com', 'password': 'testpass123'}
                        )
                        Comment.objects.create(
                            post=post,
                            user=comment_user,
                            comment_text=f'Test comment {k} on post {j}',
                            raiting=1
                        )

            self.stdout.write(self.style.SUCCESS(
                f'Создано {len(authors)} авторов, {len(authors) * posts_per_author} постов, '
                f'{len(authors) * posts_per_author * comments_per_post} комментариев'
            ))
            return authors

        except Exception as e:
            logger.error(f"Ошибка создания тестовых данных: {e}")
            return None

    def test_sequential_rating_update(self, authors):
        """Последовательное обновление рейтинга"""
        start_time = time.time()

        for author in authors:
            author.update_rating()  # Используем обычный метод

        end_time = time.time()
        duration = end_time - start_time

        logger.info(
            f"ПОСЛЕДОВАТЕЛЬНОЕ ОБНОВЛЕНИЕ РЕЙТИНГА: Обновлено {len(authors)} авторов "
            f"за {duration:.2f} секунд ({len(authors)/duration:.2f} авторов/секунду)"
        )

        return duration

    def test_threaded_rating_update(self, authors):
        """Многопоточное обновление рейтинга"""
        start_time = time.time()

        def update_author_rating(author):
            return author.update_rating_parallel()  # Используем многопоточный метод

        with ThreadPoolExecutor(max_workers=5) as executor:
            list(executor.map(update_author_rating, authors))

        end_time = time.time()
        duration = end_time - start_time

        logger.info(
            f"МНОГОПОТОЧНОЕ ОБНОВЛЕНИЕ РЕЙТИНГА: Обновлено {len(authors)} авторов "
            f"за {duration:.2f} секунд ({len(authors)/duration:.2f} авторов/секунду)"
        )

        return duration

    def print_results(self, author_count, sequential_time, threaded_time):
        """Вывод сравнительных результатов"""

        self.stdout.write("\n" + "="*80)
        self.stdout.write(self.style.SUCCESS("РЕЗУЛЬТАТЫ ТЕСТИРОВАНИЯ ОБНОВЛЕНИЯ РЕЙТИНГА"))
        self.stdout.write("="*80)

        # Расчет улучшения
        improvement = ((sequential_time - threaded_time) / sequential_time) * 100

        # Результаты последовательного обновления
        self.stdout.write(
            self.style.WARNING(
                f"1. ПОСЛЕДОВАТЕЛЬНОЕ ОБНОВЛЕНИЕ РЕЙТИНГА:\n"
                f"   Время: {sequential_time:.2f} сек\n"
                f"   Авторов: {author_count}\n"
                f"   Скорость: {author_count/sequential_time:.2f} авторов/сек"
            )
        )

        # Результаты многопоточного обновления
        self.stdout.write(
            self.style.WARNING(
                f"\n2. МНОГОПОТОЧНОЕ ОБНОВЛЕНИЕ РЕЙТИНГА (5 потоков):\n"
                f"   Время: {threaded_time:.2f} сек\n"
                f"   Авторов: {author_count}\n"
                f"   Скорость: {author_count/threaded_time:.2f} авторов/сек\n"
                f"   УЛУЧШЕНИЕ: {improvement:+.1f}%"
            )
        )

        # Сводная таблица
        self.stdout.write("\n" + self.style.SUCCESS("СВОДНАЯ ТАБЛИЦА:"))
        self.stdout.write("-" * 80)
        self.stdout.write("Метод              | Время (сек) | Скорость (авторов/сек) | Улучшение")
        self.stdout.write("-" * 80)
        self.stdout.write(f"Последовательный   | {sequential_time:11.2f} | {author_count/sequential_time:23.2f} | -")
        self.stdout.write(f"Многопоточный (5)  | {threaded_time:11.2f} | {author_count/threaded_time:23.2f} | {improvement:+.1f}%")

        # Рекомендации
        self.stdout.write("\n" + self.style.SUCCESS("РЕКОМЕНДАЦИИ:"))
        if improvement > 20:
            self.stdout.write("✓ Многопоточность дает значительное улучшение для обновления рейтинга")
            self.stdout.write("✓ Рекомендуется использовать многопоточность для сложных вычислений")
        elif improvement > 0:
            self.stdout.write("○ Многопоточность дает небольшое улучшение")
            self.stdout.write("○ Можно использовать для периодических задач обновления")
        else:
            self.stdout.write("✗ Многопоточность не дает преимуществ для обновления рейтинга")
            self.stdout.write("✗ Возможны проблемы с блокировками БД")

    def cleanup_test_data(self, authors):
        """Очистка тестовых данных"""
        try:
            # Удаляем тестовые данные
            for author in authors:
                # Удаляем посты автора (комментарии удалятся каскадом)
                Post.objects.filter(author=author).delete()
                # Удаляем автора и пользователя
                author.user.delete()
                author.delete()

            self.stdout.write(self.style.SUCCESS("Тестовые данные очищены"))
        except Exception as e:
            logger.error(f"Ошибка при очистке тестовых данных: {e}")
            self.stdout.write(self.style.ERROR(f"Ошибка при очистке: {e}"))