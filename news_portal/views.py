# ___________________ НАЧАЛО ИМПОРТА КОМПОНЕНТОВ _________________________
from django.conf import settings
import time
from datetime import datetime
import datetime as dt

# для работы с авторизайций пользователей #
from django.contrib.auth.decorators import login_required, permission_required
from django.contrib.auth.mixins import LoginRequiredMixin  # специальный миксин для представлений,
from django.contrib.auth.models import User
# работающих тольбко после авторизации. Альтернатива комбинации login_required (method_decorator)

# для работы с почтовой рассылкой
from django.core.mail import EmailMultiAlternatives, mail_managers, send_mail  # почтовая рассылка
# c применением шаблона HTML (EmailMultiAlternatives) и функция с обработкой сигналов
from django.template.loader import render_to_string  # рендера HTML в строку
from django.db.models.signals import post_init
from django.dispatch import receiver
import django.dispatch as dj_ds

# модели и представления
from django.views import View
from django.views.generic import ListView, DetailView
from .models import Post, Author, Comment, Category, Mail, PostCategory, UserSubcribes

# фильтры и формы
from .filters import PostFilter
from .forms import PostForm, PostCreateForm, SubsribeForm

# загрузка страниц и исключения
from django.shortcuts import reverse, render, redirect
from django.core.exceptions import ObjectDoesNotExist

# импорты для удаления тестовых пользователей (для отработки при создании проекта)
from allauth.socialaccount.models import SocialAccount
from allauth.socialaccount.models import EmailAddress

from pprint import pprint
from django.db import models
from .tasks import test_sleep, hello_world, test_comments, run_performance_comparison
from django.http import HttpResponse, HttpResponseRedirect, JsonResponse
from celery.result import AsyncResult

# ----------- КЭШ ---------------
from django.core.cache import cache
from django.views.decorators.cache import cache_page
from redis import Redis
import json
from django.core.serializers.json import DjangoJSONEncoder
from .tasks import test_mailing_performance, compare_all_performance_tests, test_rating_performance

# ---------- ЛОГГИРОВАНИЕ ---------
import logging
# logger = logging.getLogger(__name__)
logger = logging.getLogger('django.server')
# ___________ КОНЕЦ ИМПОРТА КОМПОНЕНТОВ ___________#


class PostsList(LoginRequiredMixin, ListView):  # класс для показа общего списка всех публикаций
    # Указываем модель, объекты которой мы будем выводить
    model = Post
    # Поле, которое будет использоваться для сортировки объектов
    # ordering = 'create_time'
    # Указываем имя шаблона, в котором будут все инструкции о том,
    # как именно пользователю должны быть показаны наши объекты
    template_name = 'flatpages/news.html'
    # Это имя списка, в котором будут лежать все объекты.
    # Его надо указать, чтобы обратиться к списку объектов в html-шаблоне.
    context_object_name = 'post'
    paginate_by = 10
    edit_subscribe = None  # переменная, сигнализирующая о доступности редактирования подписки пользователем

    def form(self):  # метод для присвоения формы, используемой при подписке на категории новостей
        form = SubsribeForm(initial={'category': Category.objects.filter(
            usersubcribes__subcribe=self.request.user)})
        if self.request.path == '/news/edit_subscribe/':
            form.fields['category'].disabled = False
        return form

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['form'] = self.form
        context['is_not_author'] = not self.request.user.groups.filter(name='authors').exists()

        if self.request.path == reverse('edit_subscribe'):
            self.edit_subscribe = True
        context['edit_subscribe'] = self.edit_subscribe
        return context

    def post(self, request, *args, **kwargs):
        subscriptions = []  # список, которая принимает от формы категории,
        # на которые пользователь хочет подписаться
        del_subscriptions = []  # переменная, которая принимает список категорий
        # на удаление если с них пользователь убирает галочку
        user = request.user
        if request.method == 'POST':
            if request.POST['subscribe'] == 'Редактировать подписку':
                # здесь требуется код, который бы делал доступной форму для редактирования
                # подписок пользователя
                return redirect('edit_subscribe')
            else:
                form = SubsribeForm(request.POST)
                form.fields['category'].disabled = False
                if form.is_valid():  # если пользователь выбрал хотя бы одну категорию
                    # то формируется список категорий для добавления в БД, если пользователь еще
                    # на неё не подписан
                    subscriptions = [i_category for i_category in form.cleaned_data['category'] if not
                    UserSubcribes.objects.filter(subcribe=user, category=i_category)]

                    # если пользователь снял галочку с категории, на которую подписан,
                    # то она добавится в список на удаление
                    for i_category in Category.objects.all():
                        if (i_category not in form.cleaned_data['category'] and
                                UserSubcribes.objects.filter(subcribe=user, category=i_category)):
                            del_subscriptions.append(i_category)

                else:  # если ни одна категория не отмечена, значит все подписки пользователя
                    # добавятся в список на удаление
                    del_subscriptions = [i_category for i_category in Category.objects.all()
                                         if UserSubcribes.objects.filter
                                         (subcribe=user, category=i_category)]

                # удаление и добавление подписок
                for i_category in del_subscriptions:
                    subscribe_obj = UserSubcribes.objects.get(subcribe=user, category=i_category)
                    subscribe_obj.delete()
                for i_category in subscriptions:
                    UserSubcribes.objects.create(subcribe=user, category=i_category)
                return redirect('main_page')


class PostDetail(LoginRequiredMixin, DetailView):  # детальная информация конкретного поста
    model = Post
    template_name = 'flatpages/post.html'
    context_object_name = 'post'
    queryset = Post.objects.all()

    def get_context_data(self, **kwargs):  # модернизация контекста для отображения комментариев
        # на отдельной странице поста
        context = super().get_context_data(**kwargs)
        context['comm'] = Comment.objects.filter(post_id=self.kwargs['pk'])
        form = PostForm(initial={'title': self.object.title,
                                 'content': self.object.content,
                                 'create_time': self.object.create_time,
                                 'author': self.object.author,
                                 'postType': self.object.postType,
                                 'category': Category.objects.filter(postcategory__post=self.object)
                                 }
                        )
        form.fields['author'].disabled = True
        form.fields['title'].disabled = True
        form.fields['content'].disabled = True
        form.fields['postType'].disabled = True
        form.fields['category'].disabled = True
        context['form'] = form
        context['id'] = self.object.pk  # переменная контекста, передающая id поста

        # переменная передающая в контекст информациюЮ обладает ли пользователь правами авторо
        context['is_author'] = self.request.user.groups.filter(name='authors').exists()
        return context

    def get_object(self, queryset=None):
        post = cache.get(f'post-{self.kwargs["pk"]}', None)
        if post is None:
            post = super().get_object(queryset=self.queryset)
            cache.set(f'post-{self.kwargs["pk"]}', post)
        return post


class PostFilterView(LoginRequiredMixin, ListView):  # класс для отображения фильтра поста на отдельной HTML странице 'search.html'
    model = Post
    template_name = 'flatpages/search.html'
    context_object_name = 'post'
    paginate_by = 3

    def get_queryset(self):
        queryset = super().get_queryset()
        self.filter = PostFilter(self.request.GET, queryset)
        return self.filter.qs

    def get_context_data(self, **kwargs):  # добавление в контекст фильтра
        context = super().get_context_data(**kwargs)
        context['filter'] = self.filter
        return context


@login_required
@permission_required('news_portal.add_post', raise_exception=True)
def create_post(request):  # функция для создания и добавления новой публикации
    delta = datetime.now(dt.timezone.utc) - dt.timedelta(days=1)
    if Post.objects.filter(create_time__gte=delta, author__user=request.user).count() > 3:
        return render(request, 'posts_limit.html')

    form = PostCreateForm()
    form.fields['author'].queryset = Author.objects.filter(user=request.user)
    # принимающая значение True, если пользователь относится к группе авторов

    if request.method == 'POST':
        form = PostCreateForm(request.POST)
        if form.is_valid():
            form.save()
            # post=form.save()
            # post_id, user_id = post.pk, request.user.id
            return render(request, 'flatpages/messages.html', {'state': 'Новая публикация добавлена успешно!'})
    return render(request, 'flatpages/edit.html', {'form': form, 'button': 'Опубликовать'})


@login_required
@permission_required('news_portal.change_post', raise_exception=True)
def edit_post(request, pk):  # функция для редактирования названия и содержания поста
    try:
        post = Post.objects.get(pk=pk)
        if post.author.user == request.user:  # если публикация принадлежит
            # текущему авторизованному пользователю
            logger.info('208')
            # обладает ли пользователь правами автора публикаций
            is_author = request.user.groups.filter(name='authors').exists()
            logger.info('211')
            form = PostForm(initial={'create_time': post.create_time,
                                     'author': post.author,
                                     'postType': post.postType,
                                     'title': post.title,
                                     'content': post.content,
                                     'category': Category.objects.filter(postcategory__post=post)
                                     })
            logger.info('219')
            form.fields['postType'].disabled = True
            form.fields['author'].disabled = True
            form.fields['category'].queryset = Category.objects.all()
            form.fields['category'].disabled = True
            form.fields['category'].required = False
            logger.info('225')
            if request.method == 'POST':
                form = PostForm(request.POST, post)
                form.fields['postType'].required = False
                form.fields['author'].required = False
                form.fields['create_time'].required = False
                form.fields['category'].required = False
                logger.info('232')
                try:
                    state = None  # переменная для контекста отображающая сообщение для пользователя о результатах действий
                    if form.is_valid():
                        post = Post.objects.filter(pk=pk).update(**{'author': post.author,
                                                                    'postType': post.postType,
                                                                    'create_time': post.create_time,
                                                                    'title': form.cleaned_data['title'],
                                                                    'content': form.cleaned_data['content']})
                        logger.info('241')
                        # post.save()
                        logger.info('243')
                        # cache.delete(f'post-pk') # после сохранения поста удаляем кэш
                        state = 'Изменения успешно сохранены.'
                        logger.info('246')
                except TypeError:
                    state = 'Возникла ошибка! Возможно причина в превышении лимита названия поста, попавшего в БД не через форму'
                return render(request, 'flatpages/messages.html', {'state': state})
            return render(request, 'flatpages/edit.html', {'form': form, 'button': 'Сохранить изменения', 'is_author': is_author})
        return render(request, '403.html', {'not_your_publication': True})
    except Exception as e:
        logger.error(f'main_ERROR = {e}')


@login_required
@permission_required('news_portal.delete_post', raise_exception=True)
def delete_post(request, pk):
    post = Post.objects.get(pk=pk)
    if post.author.user == request.user:
        if request.method == 'POST':
            post.delete()
            return render(request, 'flatpages/messages.html', {'state': 'Пост успешно удален'})
        return render(request, 'flatpages/del_post.html', {'post': post})
    return render(request, '403.html', {'not_your_publication': True})


class MailView(View):
    def get(self, request, *args, **kwargs):
        return render(request, 'flatpages/mail/mail.html', {})

    def post(self, request, *args, **kwargs):
        user_2 = User.objects.get(pk=62)
        post = Post.objects.get(pk=request.POST.get('post'))
        message = (f'Здравствуй, { request.user.username }!\n'
                   f'Рады сообщить, о выходе новой публикации с названием "{ post.title }".\n'
                   f'Новая публикация в твоём любимом разделе!\n'
                   f'Краткая выдержка:\n'
                   f'{ post.content[:151] }...')  # шаблон сообщения, сохраняемый в БД модели Mail после отправки
        mail = Mail(subscriber=request.user,
                    message=message,
                    date=request.POST.get('date'))
        html_message = render_to_string('flatpages/mail/send_html_mail.html', {'post': post, 'username': request.user.username})
        email_message = EmailMultiAlternatives(subject=f'{post.title}', body=message,
                                               to=['said-bah@yandex.ru', 'rfa-kstu@yandex.ru', 'movchanahsmk@gmail.com']
                                               )
        email_message.attach_alternative(html_message, 'text/html')
        email_message.send()
        mail.save()
        return redirect('news_mail')


# представление для тестирования разных задач
# @cache_page(4)
def test(request):
    try:
        a = 1 / 0
        return render(request, 'test.html', {'posts': 'posts'})
    except ZeroDivisionError as e:
        logger.error('Real error', exc_info=True)
        return render(request, 'test.html')


def ts(request):
    pst = Post.objects.get(pk=1)
    logger.info('Кутагыpst')

    return render(request,
                  '403.html',
                  {'aa': pst.title})


# -! Неиспользуемые классы ниже
class CommListView(ListView):  # класс для отобрпажения
    model = Comment
    template_name = 'flatpages/comm.html'
    context_object_name = 'cmts'


# ========== НОВЫЕ ПРЕДСТАВЛЕНИЯ ДЛЯ ТЕСТИРОВАНИЯ ПРОИЗВОДИТЕЛЬНОСТИ ==========

def performance_test_view(request):
    """Представление для запуска теста производительности через веб-интерфейс"""
    if request.method == 'POST':
        try:
            record_count = int(request.POST.get('record_count', 300))
            
            # Проверяем, что количество записей в разумных пределах
            if record_count < 1 or record_count > 10000:
                return JsonResponse({
                    'status': 'error',
                    'message': 'Количество записей должно быть от 1 до 10000'
                })
            
            # Запускаем асинхронную задачу
            task = run_performance_comparison.delay(record_count)
            
            logger.info(f"Запущено тестирование производительности для {record_count} записей, task_id: {task.id}")
            
            return JsonResponse({
                'status': 'success',
                'task_id': task.id,
                'message': f'Тестирование запущено для {record_count} записей. ID задачи: {task.id}'
            })
        except Exception as e:
            logger.error(f"Ошибка при запуске тестирования: {e}")
            return JsonResponse({
                'status': 'error',
                'message': f'Ошибка при запуске тестирования: {str(e)}'
            })
    
    # GET запрос - показываем форму
    return render(request, 'flatpages/performance_test.html')


def performance_test_results(request, task_id):
    """Получение результатов тестирования"""
    try:
        task_result = AsyncResult(task_id)
        
        response_data = {
            'task_id': task_id,
            'status': task_result.status,
        }
        
        if task_result.ready():
            if task_result.successful():
                response_data['result'] = task_result.result
                logger.info(f"Задача {task_id} завершена успешно")
            else:
                response_data['error'] = str(task_result.result)
                logger.error(f"Задача {task_id} завершена с ошибкой: {task_result.result}")
        else:
            logger.info(f"Задача {task_id} еще выполняется, статус: {task_result.status}")
        
        return JsonResponse(response_data)
    except Exception as e:
        logger.error(f"Ошибка при получении результатов задачи {task_id}: {e}")
        return JsonResponse({
            'status': 'error',
            'error': f'Ошибка при получении результатов: {str(e)}'
        })


@login_required
def performance_test_direct(request):
    """Прямое тестирование производительности (синхронное)"""
    if request.method == 'POST':
        try:
            record_count = int(request.POST.get('record_count', 100))
            
            if record_count < 1 or record_count > 1000:
                return render(request, 'flatpages/performance_test.html', {
                    'error': 'Количество записей должно быть от 1 до 1000'
                })
            
            # Импортируем здесь чтобы избежать циклических импортов
            from .management.commands.performance_test import PerformanceTest, Command
            
            tester = PerformanceTest()
            cmd = Command()
            
            # Запускаем тесты
            sequential_time, sequential_success = cmd.test_sequential_creation(tester, record_count)
            threaded_5_time, threaded_5_success = cmd.test_threaded_creation(tester, record_count, 5)
            threaded_10_time, threaded_10_success = cmd.test_threaded_creation(tester, record_count, 10)
            
            # Расчет улучшения
            improvement_5 = ((sequential_time - threaded_5_time) / sequential_time) * 100
            improvement_10 = ((sequential_time - threaded_10_time) / sequential_time) * 100
            
            results = {
                'record_count': record_count,
                'sequential': {
                    'time': sequential_time,
                    'success': sequential_success,
                    'speed': record_count / sequential_time if sequential_time > 0 else 0
                },
                'threaded_5': {
                    'time': threaded_5_time,
                    'success': threaded_5_success,
                    'speed': record_count / threaded_5_time if threaded_5_time > 0 else 0,
                    'improvement': improvement_5
                },
                'threaded_10': {
                    'time': threaded_10_time,
                    'success': threaded_10_success,
                    'speed': record_count / threaded_10_time if threaded_10_time > 0 else 0,
                    'improvement': improvement_10
                }
            }
            
            return render(request, 'flatpages/performance_results.html', {
                'results': results
            })
            
        except Exception as e:
            logger.error(f"Ошибка при прямом тестировании: {e}")
            return render(request, 'flatpages/performance_test.html', {
                'error': f'Ошибка при тестировании: {str(e)}'
            })
    
    return render(request, 'flatpages/performance_test.html')


def performance_status(request):
    """Статус системы для тестирования производительности"""
    import psutil
    import os
    
    # Информация о системе
    system_info = {
        'cpu_count': psutil.cpu_count(),
        'memory_total': psutil.virtual_memory().total // (1024 * 1024),  # MB
        'memory_used': psutil.virtual_memory().used // (1024 * 1024),    # MB
        'python_version': os.sys.version,
    }
    
    # Информация о базе данных
    db_info = {
        'post_count': Post.objects.count(),
        'author_count': Author.objects.count(),
        'category_count': Category.objects.count(),
    }
    
    return JsonResponse({
        'system': system_info,
        'database': db_info,
        'timestamp': datetime.now().isoformat()
    })


def mailing_performance_test_view(request):
    """Представление для тестирования производительности рассылки"""
    if request.method == 'POST':
        try:
            subscriber_count = int(request.POST.get('subscriber_count', 300))
            
            if subscriber_count < 1 or subscriber_count > 1000:
                return JsonResponse({
                    'status': 'error',
                    'message': 'Количество подписчиков должно быть от 1 до 1000'
                })
            
            # Запускаем асинхронную задачу
            task = test_mailing_performance.delay(subscriber_count)
            
            logger.info(f"Запущено тестирование рассылки для {subscriber_count} подписчиков, task_id: {task.id}")
            
            return JsonResponse({
                'status': 'success',
                'task_id': task.id,
                'message': f'Тестирование рассылки запущено для {subscriber_count} подписчиков. ID задачи: {task.id}'
            })
        except Exception as e:
            logger.error(f"Ошибка при запуске тестирования рассылки: {e}")
            return JsonResponse({
                'status': 'error',
                'message': f'Ошибка при запуске тестирования рассылки: {str(e)}'
            })
    
    # GET запрос - показываем форму
    return render(request, 'flatpages/mailing_performance_test.html')


def rating_performance_test_view(request):
    """Представление для тестирования производительности обновления рейтинга"""
    if request.method == 'POST':
        try:
            author_count = int(request.POST.get('author_count', 50))
            posts_per_author = int(request.POST.get('posts_per_author', 10))
            comments_per_post = int(request.POST.get('comments_per_post', 5))

            if author_count < 1 or author_count > 200:
                return JsonResponse({
                    'status': 'error',
                    'message': 'Количество авторов должно быть от 1 до 200'
                })

            # Запускаем асинхронную задачу
            task = test_rating_performance.delay(author_count, posts_per_author, comments_per_post)

            logger.info(f"Запущено тестирование обновления рейтинга для {author_count} авторов, task_id: {task.id}")

            return JsonResponse({
                'status': 'success',
                'task_id': task.id,
                'message': f'Тестирование обновления рейтинга запущено для {author_count} авторов. ID задачи: {task.id}'
            })
        except Exception as e:
            logger.error(f"Ошибка при запуске тестирования обновления рейтинга: {e}")
            return JsonResponse({
                'status': 'error',
                'message': f'Ошибка при запуске тестирования обновления рейтинга: {str(e)}'
            })

    # GET запрос - показываем форму
    return render(request, 'flatpages/rating_performance_test.html')


def all_performance_test_view(request):
    """Запуск всех тестов производительности"""
    if request.method == 'POST':
        try:
            # Запускаем сравнение всех тестов
            task = compare_all_performance_tests.delay()
            
            return JsonResponse({
                'status': 'success',
                'task_id': task.id,
                'message': 'Запущено полное тестирование производительности'
            })
        except Exception as e:
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            })
    
    return render(request, 'flatpages/all_performance_test.html')