from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm

from progression.catalog import SKILLS


class RegistrationForm(UserCreationForm):
    first_name = forms.CharField(label="Имя", max_length=150, required=False, help_text="Как вас видят друзья.")

    class Meta(UserCreationForm.Meta):
        model = get_user_model()
        fields = ("first_name", "username")


class ProfileForm(forms.ModelForm):
    class Meta:
        model = get_user_model()
        fields = ("first_name",)
        labels = {"first_name": "Имя"}
        help_texts = {"first_name": "Если оставить поле пустым, друзья увидят ваш логин."}


def assessment_field(label, answers):
    return forms.TypedChoiceField(
        label=label,
        choices=[("", "Выберите вариант"), *enumerate(answers, start=1)],
        coerce=int,
    )


class OnboardingForm(forms.Form):
    experience = assessment_field("Сколько у вас опыта?", (
        "Ещё не катался или только пробую",
        "Несколько дней на склоне",
        "Катаюсь один или два сезона",
        "Регулярно катаюсь несколько сезонов",
        "Много сезонов систематической практики",
    ))
    technique = assessment_field("Что получается с поворотами?", (
        "Учусь тормозить и менять кант",
        "Связываю повороты на пологом склоне",
        "Управляю скоростью и длиной поворотов",
        "Уверенно меняю ритм и технику по ситуации",
        "Сохраняю выбранную траекторию на меняющемся рельефе",
    ))
    terrain = assessment_field("Где вам комфортно кататься?", (
        "На учебном склоне или пока нигде",
        "На простых подготовленных трассах",
        "На трассах средней сложности",
        "На знакомых крутых трассах с разным покрытием",
        "На сложном рельефе и неоднородном покрытии",
    ))
    skills = forms.MultipleChoiceField(
        label="Какие навыки уже есть?",
        choices=[(skill.slug, skill.title) for skill in SKILLS],
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )

    def assessment(self):
        return {key: self.cleaned_data[key] for key in ("experience", "technique", "terrain")}

    def estimated_level(self):
        return sorted(self.assessment().values())[1]
