from django.urls import path
from django.views.decorators.cache import cache_page
from .views import (PostsList, PostDetail, PostFilterView, create_post, edit_post,
                   delete_post, MailView, test, performance_test_view, 
                   performance_test_results, performance_test_direct, performance_status)
from .views import mailing_performance_test_view, all_performance_test_view
from .views import rating_performance_test_view, all_performance_test_view


urlpatterns = [
    path('', cache_page(0)(PostsList.as_view()), name='main_page'),
    path('edit_subscribe/', PostsList.as_view(), name='edit_subscribe'),
    path('<int:pk>/', PostDetail.as_view(), name='post_detail'),
    path('search/', PostFilterView.as_view(), name='search_post'),
    path('create/', create_post, name='create_post'),
    path('<int:pk>/edit/', edit_post, name='edit_post'),
    path('<int:pk>/delete/', delete_post, name='delete_post'),
    path('mail/', MailView.as_view(), name='news_mail'),
    
    # тестовый URL для апробирования разных задач
    path('test/', test, name='test'),
    path('test/del', test, name='test_del'),
    
    # URL для тестирования производительности
    path('performance-test/', performance_test_view, name='performance_test'),
    path('performance-test/results/<str:task_id>/', performance_test_results, name='performance_test_results'),
    path('performance-test/direct/', performance_test_direct, name='performance_test_direct'),
    path('performance-status/', performance_status, name='performance_status'),
    
    # URL для тестирования производительности рассылки
    path('performance-test/mailing/', mailing_performance_test_view, name='mailing_performance_test'),
    path('performance-test/all/', all_performance_test_view, name='all_performance_test'),
    
    # URL для тестирования производительности обновления рейтинга
    path('performance-test/rating/', rating_performance_test_view, name='rating_performance_test'),
    path('performance-test/all/', all_performance_test_view, name='all_performance_test'),

]