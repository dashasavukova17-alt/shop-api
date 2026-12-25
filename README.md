\# Shop REST API



Запуск

1\. py -m venv venv

2\. venv\\Scripts\\activate

3\. pip install -r requirements.txt

4\. python -m uvicorn main:app --reload



Swagger

http://127.0.0.1:8000/docs



Проверка

1\. POST /register — регистрация

2\. POST /login — авторизация

3\. POST /products — создание товаров

4\. POST /cart/add — добавление в корзину

5\. GET /cart — просмотр корзины

6\. POST /orders/checkout — оформление заказа

7\. GET /orders — история заказов

