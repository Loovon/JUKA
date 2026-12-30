from django import forms
from .models import SellerProfile
from .models import ShopImage
from .models import Shop
from categories.models import Category

class SellerProfileForm(forms.ModelForm):
    class Meta:
        model = SellerProfile
        fields = ['store_name', 'store_description', 'address', 'phone_number']
        widgets = {
            'store_name': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g. Kenyatta Hardware',
                'minlength': '3',
            }),
            'store_description': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Tell buyers what you sell, your location and what makes you different…',
                'minlength': '20',
            }),
            'phone_number': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': '07XX XXX XXX',
                'type': 'tel',
            }),
            'address': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g. Nairobi CBD, Mombasa Road',
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['store_name'].required = True
        self.fields['store_description'].required = True
        self.fields['phone_number'].required = True
        self.fields['address'].required = False


from .models import Advert


class AdvertForm(forms.ModelForm):
    parent_category = forms.ModelChoiceField(
        queryset=Category.objects.filter(parent__isnull=True),
        required=False
    )

    subcategory = forms.ModelChoiceField(
        queryset=Category.objects.all(),
        required=False
    )

    class Meta:
        model = Advert
        fields = [
            "title",
            "description",
            "parent_category",
            "subcategory",
            "price",
            "type",
            "size",
            "thickness",
            "color",
            "weight",
            "shape",
            "image",
            "attributes",
            "active",
        ]

        widgets = {
            "description": forms.Textarea(attrs={
                "rows": 5,
                "placeholder": (
                    "Describe the product clearly. Include its material, "
                    "size, intended use, features and condition where applicable."
                ),
            }),
            "attributes": forms.Textarea(attrs={"rows": 2}),
            "image": forms.ClearableFileInput(attrs={"required": False}),
        }

        help_texts = {
            "description": (
                "Help buyers understand exactly what you are selling. "
                "Include accurate product details such as material, dimensions, "
                "features, intended use and condition. Only include details "
                "that you can confirm."
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['image'].required = False
        self.fields['active'].initial = True  # default to published

        if 'parent_category' in self.data:
            try:
                parent_id = int(self.data.get('parent_category'))
                self.fields['subcategory'].queryset = Category.objects.filter(parent_id=parent_id)
            except (ValueError, TypeError):
                self.fields['subcategory'].queryset = Category.objects.all()
        elif self.instance.pk and self.instance.parent_category:
            self.fields['subcategory'].queryset = Category.objects.filter(
                parent=self.instance.parent_category
            )

    def save(self, commit=True):
        advert = super().save(commit=False)
        if commit:
            advert.save()
        return advert


class ShopImageForm(forms.ModelForm):
    class Meta:
        model = ShopImage
        fields = ["image"]

    image = forms.ImageField(required=True)


class ShopSettingsForm(forms.ModelForm):
    class Meta:
        model = Shop
        fields = [
            "shop_name", "description", "location", "latitude", "longitude",
            "logo", "banner",
            "email", "phone", "address", "delivery_areas",
            "payment_number", "bank_account",
            "refund_policy", "delivery_policy",
            "active", "notify_on_order", "rank",
        ]
        labels = {
            "shop_name": "Shop Name",
            "description": "About Your Shop",
            "location": "Location Name",
            "latitude": "Latitude",
            "longitude": "Longitude",
            "logo": "Shop Logo",
            "banner": "Shop Banner",
            "payment_number": "M-Pesa Number",
            "bank_account": "Bank Account",
            "refund_policy": "Refund Policy",
            "delivery_policy": "Delivery Policy",
            "active": "Active Shop",
            "notify_on_order": "Notify me on new orders",
            "rank": "Membership Rank",
        }
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3, "class": "form-control"}),
            "delivery_areas": forms.Textarea(attrs={"rows": 2, "class": "form-control"}),
            "refund_policy": forms.Textarea(attrs={"rows": 2, "class": "form-control"}),
            "delivery_policy": forms.Textarea(attrs={"rows": 2, "class": "form-control"}),
            "shop_name": forms.TextInput(attrs={"class": "form-control"}),
            "location": forms.TextInput(attrs={"class": "form-control", "id": "id_location"}),
            "email": forms.EmailInput(attrs={"class": "form-control"}),
            "phone": forms.TextInput(attrs={"class": "form-control"}),
            "address": forms.TextInput(attrs={"class": "form-control"}),
            "payment_number": forms.TextInput(attrs={"class": "form-control"}),
            "bank_account": forms.TextInput(attrs={"class": "form-control"}),
            "latitude": forms.HiddenInput(),
            "longitude": forms.HiddenInput(),
            "active": forms.CheckboxInput(attrs={"class": "form-check-input", "role": "switch"}),
            "notify_on_order": forms.CheckboxInput(attrs={"class": "form-check-input", "role": "switch"}),
        }
