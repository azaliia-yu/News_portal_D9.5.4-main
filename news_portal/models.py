from random import randint as rint
from django.db import models
from django.core.validators import MinValueValidator
from django.core.cache import cache
from django.contrib.auth.models import User
from datetime import datetime
import datetime as dt
from django.conf import settings
from concurrent.futures import ThreadPoolExecutor
import time
import logging

# Использовать специальные логгеры для многопоточности
multithreading_logger = logging.getLogger('multithreading')
performance_logger = logging.getLogger('performance')
logger = logging.getLogger(__name__)

class Author(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    raiting = models.IntegerField(default=0)
    state = False

    def __str__(self):
        return self.user.username

    def update_rating(self):
        # обновление рейтинга автора по трем критериям
        start_time = time.time()

        # Расчет рейтинга постов автора
        _raiting = Post.objects.filter(author_id=self.id).values('raiting')
        post_raiting = 0
        for pst in _raiting:
            post_raiting += pst['raiting']
        post_raiting *= 3  # утроенное значение суммы рейтингов постов

        # Расчет рейтинга комментов автора
        _raiting = Comment.objects.filter(user_id=self.user.id).values('raiting')
        comm_raiting = 0
        for cmt in _raiting:
            comm_raiting += cmt['raiting']

        # Расчет суммы рейтингов комментов к статьям автора
        _raiting = Comment.objects.filter(post__author=self).values('raiting')
        comm_posts_raiting = 0
        for cmt_pst in _raiting:
            comm_posts_raiting += cmt_pst['raiting']

        self.raiting = post_raiting + comm_raiting + comm_posts_raiting
        self.save()
        
        end_time = time.time()
        duration = end_time - start_time
        performance_logger.info(f"Последовательное обновление рейтинга автора {self.user.username}", 
                               extra={'duration': duration})

    def update_rating_parallel(self):
        """Многопоточное обновление рейтинга"""
        start_time = time.time()
        multithreading_logger.info(f"Запуск многопоточного обновления рейтинга для автора {self.user.username}")
        
        def calculate_post_rating():
            thread_start = time.time()
            _raiting = Post.objects.filter(author_id=self.id).values('raiting')
            result = sum(pst['raiting'] for pst in _raiting) * 3
            thread_duration = time.time() - thread_start
            multithreading_logger.debug(f"Поток расчета рейтинга постов завершен за {thread_duration:.3f}с")
            return result
        
        def calculate_comment_rating():
            thread_start = time.time()
            _raiting = Comment.objects.filter(user_id=self.user.id).values('raiting')
            result = sum(cmt['raiting'] for cmt in _raiting)
            thread_duration = time.time() - thread_start
            multithreading_logger.debug(f"Поток расчета рейтинга комментариев завершен за {thread_duration:.3f}с")
            return result
        
        def calculate_comment_posts_rating():
            thread_start = time.time()
            _raiting = Comment.objects.filter(post__author=self).values('raiting')
            result = sum(cmt_pst['raiting'] for cmt_pst in _raiting)
            thread_duration = time.time() - thread_start
            multithreading_logger.debug(f"Поток расчета рейтинга комментариев к постам завершен за {thread_duration:.3f}с")
            return result
        
        multithreading_logger.info(f"Создание ThreadPoolExecutor с 3 потоками")
        with ThreadPoolExecutor(max_workers=3) as executor:
            future_post = executor.submit(calculate_post_rating)
            future_comm = executor.submit(calculate_comment_rating)
            future_comm_posts = executor.submit(calculate_comment_posts_rating)
            
            post_raiting = future_post.result()
            comm_raiting = future_comm.result()
            comm_posts_raiting = future_comm_posts.result()
        
        self.raiting = post_raiting + comm_raiting + comm_posts_raiting
        self.save()
        
        end_time = time.time()
        duration = end_time - start_time
        
        performance_logger.info(f"Многопоточное обновление рейтинга автора {self.user.username}", 
                               extra={'duration': duration})
        
        multithreading_logger.info(f"Author {self.user.username} rating updated in {duration:.3f}s "
                   f"(parallel) - New rating: {self.raiting}")
        
        return self.raiting


class Category(models.Model):
    category = models.CharField(max_length=100, unique=True)  # тематика поста
    subscribers = models.ManyToManyField(User, through='UserSubcribes')

    def __str__(self):
        return self.category


class Post(models.Model):
    news = 'NS'
    article = 'AL'
    post_type = [(news, 'Новости'),  # список названий типа поста
                 (article, 'Статья')]
    author = models.ForeignKey(Author, on_delete=models.SET_NULL, null=True, verbose_name='Автор', related_name='post')
    postType = models.CharField(choices=post_type, default=news, max_length=2, verbose_name='Тип публикации')  # тип поста (новость/статья)
    create_time = models.DateTimeField(auto_now_add=datetime.now(tz=dt.timezone.utc))  # дата добавления поста
    category = models.ManyToManyField(Category, through='PostCategory', verbose_name='Категория публикации', related_name='post')
    title = models.CharField(max_length=50, verbose_name='Заголовок поста')  # заголовок поста
    content = models.TextField(verbose_name='Содержание поста')  # содержание поста
    raiting = models.IntegerField(default=0)  # рейтинг поста

    def __str__(self):
        return f'{self.content[:30:]}, {self.author.user.username} '

    def set_date(self, y_):  # функция изменения даты публикации в БД
        # через shell сугубо для учеьных целей
        h, m, s = rint(0, 24), rint(0, 59), rint(0, 59)
        m_, d_ = rint(1, 12), rint(1, 28)
        self.create_time = datetime(y_, m_, d_, h, m, s)
        self.save()

    # Увеличение и уменьшение рейтинга поста
    def like(self):
        self.raiting += 1
        self.save()

    def dislike(self):
        self.raiting -= 1
        self.save()

    def get_id(self):
        return self.pk

    def preview(self):  # предварительный просмотр статьи
        return f'{self.content[:124:]}......'


class PostCategory(models.Model):
    post = models.ForeignKey(Post, on_delete=models.CASCADE)
    category = models.ForeignKey(Category, on_delete=models.CASCADE)

    def __str__(self):
        return self.category.category


class Comment(models.Model):
    post = models.ForeignKey(Post, on_delete=models.CASCADE)
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    comment_text = models.CharField(max_length=200)
    create_time = models.DateTimeField(auto_now_add=True)
    raiting = models.IntegerField(default=0)

    # Увеличение и уменьшение рейтинга комментариев
    def like(self):
        self.raiting += 1
        self.save()

    def dislike(self):
        self.raiting -= 1
        self.save()


class Mail(models.Model):  # модель для работы с почтой
    subject = models.CharField(null=True, max_length=250)  # тема письма
    sending_date = models.DateTimeField(auto_now_add=True)  # дата отправления электронной почты
    recepients = models.ForeignKey(User, on_delete=models.DO_NOTHING)  # список получателей
    message = models.TextField()  # сообщение или шаблон сообщения

    def __str__(self):
        return f'recepient_list={self.recepients}. Message={self.message}'


class UserSubcribes(models.Model):  # класс, определяющий на какие категории публикаци подписаны пользователи
    subcribe = models.ForeignKey(User, on_delete=models.DO_NOTHING)
    category = models.ForeignKey(Category, on_delete=models.DO_NOTHING)

    def __str__(self):
        return self.subcribe.email