from django.urls import path
from . import views

urlpatterns = [
    # Auth
    path('login/',  views.LoginView.as_view(),  name='login'),
    path('signup/', views.SignupView.as_view(), name='signup'),
    path('logout/', views.LogoutView.as_view(), name='logout'),
    path('api/password-reset/request/', views.PasswordResetRequestView.as_view(), name='password_reset_request'),
    path('password-reset/confirm/',     views.PasswordResetConfirmView.as_view(),  name='password_reset_confirm'),

    # User
    path('dashboard/',     views.UserDashboardView.as_view(),     name='user_dashboard'),
    path('conversations/', views.UserConversationsView.as_view(), name='user_conversations'),
    path('profile/',       views.UserProfileView.as_view(),       name='user_profile'),

    # Chat API (session-based, browser)
    path('api/chat/',                        views.SendMessageView.as_view(),          name='send_message'),
    path('api/escalate/',                    views.EscalateConversationView.as_view(), name='escalate'),
    path('api/poll/',                        views.PollMessagesView.as_view(),         name='poll_messages'),
    path('api/conversation/<int:conv_id>/',  views.ConversationMessagesView.as_view(), name='conversation_messages'),
    path('api/feedback/',                    views.SubmitFeedbackView.as_view(),       name='submit_feedback'),
    path('api/close-chat/',                  views.UserCloseChatView.as_view(),        name='user_close_chat'),

    # Multi-channel REST API (token-based, mobile / third-party)
    path('api/v1/chat/',     views.MobileChatView.as_view(),     name='mobile_chat'),
    path('api/v1/escalate/', views.MobileEscalateView.as_view(), name='mobile_escalate'),

    # Admin
    path('admin-panel/',                      views.AdminHomeView.as_view(),           name='admin_home'),
    path('admin-panel/intents/',              views.AdminIntentsView.as_view(),        name='admin_intents'),
    path('admin-panel/history/',              views.AdminHistoryView.as_view(),        name='admin_history'),
    path('admin-panel/analytics/',            views.AdminAnalyticsView.as_view(),      name='admin_analytics'),
    path('admin-panel/settings/',             views.AdminSettingsView.as_view(),       name='admin_settings'),
    path('admin-panel/users/',                views.AdminUsersView.as_view(),          name='admin_users'),
    path('admin-panel/profile/',              views.AdminProfileView.as_view(),        name='admin_profile'),
    path('admin-panel/generate-token/',       views.GenerateApiTokenView.as_view(),   name='generate_api_token'),
    path('admin-panel/check-nlp-status/',     views.CheckNlpStatusView.as_view(),     name='check_nlp_status'),
    path('admin-panel/retrain-from-feedback/', views.RetrainFromFeedbackView.as_view(), name='retrain_from_feedback'),
    path('admin-panel/rasa/',                 views.AdminRasaView.as_view(),           name='admin_rasa'),
    path('admin-panel/rasa/train/',           views.TrainRasaModelView.as_view(),       name='train_rasa_model'),
    path('admin-panel/rasa/test/',            views.TestIntentSuggestionView.as_view(), name='test_intent_suggestion'),
    path('admin-panel/rasa/accuracy-test/',   views.RunAccuracyTestView.as_view(),      name='run_accuracy_test'),
    path('admin-panel/request-logs/',                          views.AdminRequestLogsView.as_view(),      name='admin_request_logs'),
    path('admin-panel/live-chat/',                             views.AdminLiveChatListView.as_view(),     name='admin_live_chat'),
    path('admin-panel/live-chat/<int:conv_id>/',               views.AdminLiveChatRoomView.as_view(),     name='admin_live_chat_room'),
    path('admin-panel/live-chat/<int:conv_id>/send/',          views.AdminSendAgentMessageView.as_view(), name='admin_send_agent_msg'),
    path('admin-panel/live-chat/<int:conv_id>/poll/',          views.AdminPollMessagesView.as_view(),     name='admin_poll_messages'),

    # Agent portal
    path('agent/',                                    views.AgentDashboardView.as_view(),       name='agent_dashboard'),
    path('agent/accept/<int:conv_id>/',               views.AgentAcceptConversationView.as_view(), name='agent_accept'),
    path('agent/chat/<int:conv_id>/',                 views.AgentChatRoomView.as_view(),        name='agent_chat_room'),
    path('agent/chat/<int:conv_id>/send/',             views.AgentSendMessageView.as_view(),     name='agent_send_msg'),
    path('agent/chat/<int:conv_id>/poll/',             views.AgentPollView.as_view(),            name='agent_poll'),
    path('agent/chat/<int:conv_id>/resolve/',          views.AgentResolveConversationView.as_view(), name='agent_resolve'),
    path('agent/api/pending/',                         views.AgentPendingConvsView.as_view(),    name='agent_pending'),
    path('agent/history/<int:conv_id>/',               views.AgentChatHistoryView.as_view(),     name='agent_chat_history'),
    path('agent/profile/',                             views.AgentProfileView.as_view(),         name='agent_profile'),
]
